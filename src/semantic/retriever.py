"""KPI retrieval index (RAG over the semantic layer).

Every usable catalog column becomes one document: its vendor name split into words, catalog aliases,
the glossary KPI it maps to (EN/FA name, abbreviations, definition, formula, user phrasings) and its
table context (technology, vendor, grain, operator). A question is scored with

* BM25 over word tokens (English + Persian, normalised by ``src.engine.text.normalize``),
* character 3-5-gram TF-IDF cosine over the names (catches "throghput", "تروپوت", "e-rab"),
* optionally dense embeddings when ``KPI_EMBEDDING_MODEL`` names a local sentence-transformers model
  (off by default: nothing is downloaded).

``search_kpis`` adds these scores to its rule ranking, and ``/api/kpis/search`` serves them to the UI.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
from loguru import logger

from src.engine.text import normalize
from src.semantic.glossary import GlossaryEntry, KpiGlossary, infer_technology, load_glossary, normalize_name
from src.semantic.telecom import Metric, Table, TelecomCatalog

_WORD = re.compile(r"[a-z0-9]+|[؀-ۿ]+")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
_STOP = {"the", "of", "in", "and", "for", "per", "by", "on", "at", "to", "a", "an", "is", "what", "which", "how",
         "show", "me", "give", "value", "values", "rate", "ratio", "average", "avg", "kpi", "kpis",
         "از", "در", "به", "و", "را", "با", "که", "این", "برای", "چیه", "چقدر", "چند", "است", "هست", "رو", "مقدار",
         "نرخ", "میانگین", "بده", "بگو", "نشان"}
BM25_K1, BM25_B = 1.2, 0.75


OPERATOR_WORDS = {"MTN Irancell": "mtn irancell ایرانسل", "MCI": "mci hamrah همراه اول"}
PRIMARY_BOOST = 0.03  # headline KPIs (glossary `primary: true`) win ties for vague questions
BM25_SATURATION = 8.0  # bm25 / (bm25 + 8): a solid name match (~15) -> ~0.65, one weak word (~2) -> ~0.2
RELEVANT = 0.3  # absolute relevance from which a KPI counts as a match on its own


def _stem(token: str) -> str:
    """Light English plural stemming: cells -> cell, drops -> drop (Persian and short tokens unchanged)."""
    if len(token) > 3 and token.isascii() and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokens(text: str) -> list[str]:
    """Word tokens: camelCase split, normalised, stemmed, stop words removed (keeps 2g/4g/1800/prb...)."""
    text = _CAMEL.sub(" ", text or "")
    return [_stem(t) for t in _WORD.findall(normalize(text.replace("_", " ")))
            if t not in _STOP and (len(t) > 1 or t.isdigit())]


_SHARED: dict[int, "KpiRetriever"] = {}


def shared_retriever(catalog: TelecomCatalog) -> "KpiRetriever":
    """One index per catalog object: the graph's toolkit and the API's KPI dictionary share it."""
    retriever = _SHARED.get(id(catalog))
    if retriever is None or retriever.catalog is not catalog:
        retriever = _SHARED[id(catalog)] = KpiRetriever(catalog)
    return retriever


@dataclass(frozen=True)
class Hit:
    score: float
    table: Table
    metric: Metric
    entry: GlossaryEntry | None


class KpiRetriever:
    """Hybrid BM25 + character n-gram (+ optional dense) index over catalog KPI columns."""

    def __init__(self, catalog: TelecomCatalog, glossary: KpiGlossary | None = None) -> None:
        self.catalog = catalog
        self.glossary = glossary or load_glossary()
        self.docs: list[tuple[Table, Metric, GlossaryEntry | None]] = []
        names: list[str] = []
        bags: list[Counter[str]] = []
        for table in catalog.tables.values():
            for m in table.metrics:
                if not m.usable:
                    continue
                entry = self.glossary.classify(m.source, m.column, table.technology)
                self.docs.append((table, m, entry))
                name, context = self._document(table, m, entry)
                names.append(name)
                # name words count twice: a hit on the KPI's own name beats a hit in its description
                bags.append(Counter(tokens(name) * 2 + tokens(context)))
        self._bm25_init(bags)
        self._primary = np.array([PRIMARY_BOOST if e and e.primary else 0.0 for _, _, e in self.docs])
        self._char = None
        self._char_matrix = None
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer

            self._char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=1)
            self._char_matrix = self._char.fit_transform([normalize(n) for n in names])
        except Exception as exc:  # optional: BM25 alone still works
            logger.warning("KPI retriever: character index unavailable ({})", exc)
        self._dense = None
        self._dense_matrix = None
        model = os.getenv("KPI_EMBEDDING_MODEL", "").strip()
        if model:
            self._dense_init(model, [f"{n}. {self._document(t, m, e)[1]}" for (t, m, e), n in zip(self.docs, names)])
        logger.info("KPI retriever: {} documents, {} mapped to the glossary{}", len(self.docs),
                    sum(1 for d in self.docs if d[2]), f", dense model {model}" if self._dense is not None else "")

    # -- documents -----------------------------------------------------------------------------

    @staticmethod
    def _document(table: Table, m: Metric, entry: GlossaryEntry | None) -> tuple[str, str]:
        """(name text, context text) of one KPI column."""
        name_parts = [m.source, m.column, *m.aliases]
        context_parts = [m.family.replace("_", " "), m.unit, table.technology, table.vendor, table.entity,
                         table.time_grain, OPERATOR_WORDS.get(table.operator or "MCI", table.operator)]
        tech = infer_technology(normalize_name(m.source, m.column), table.technology)
        if tech:
            context_parts.append(tech)
        if entry:
            name_parts += [entry.name, entry.name_fa, *entry.abbr, *entry.phrases]
            context_parts += [entry.definition, entry.formula]
        return " ".join(p for p in name_parts if p), " ".join(p for p in context_parts if p)

    # -- BM25 -----------------------------------------------------------------------------------

    def _bm25_init(self, bags: list[Counter[str]]) -> None:
        self._bags = bags
        self._lengths = np.array([sum(b.values()) for b in bags], dtype=float)
        self._avg = float(self._lengths.mean()) if len(bags) else 1.0
        df: Counter[str] = Counter()
        for bag in bags:
            df.update(bag.keys())
        n = len(bags)
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self._postings: dict[str, list[tuple[int, int]]] = {}
        for i, bag in enumerate(bags):
            for t, f in bag.items():
                self._postings.setdefault(t, []).append((i, f))

    def _bm25(self, query: list[str]) -> np.ndarray:
        scores = np.zeros(len(self._bags))
        for t in set(query):
            idf = self._idf.get(t)
            if idf is None:
                continue
            for i, f in self._postings[t]:
                norm = BM25_K1 * (1 - BM25_B + BM25_B * self._lengths[i] / self._avg)
                scores[i] += idf * f * (BM25_K1 + 1) / (f + norm)
        return scores

    # -- dense (optional) -------------------------------------------------------------------------

    def _dense_init(self, model: str, texts: list[str]) -> None:
        try:
            from sentence_transformers import SentenceTransformer

            self._dense = SentenceTransformer(model, local_files_only=True)
            self._dense_matrix = self._dense.encode(texts, normalize_embeddings=True, batch_size=64)
        except Exception as exc:  # never block startup on an optional model
            logger.warning("KPI retriever: dense model {} not loaded ({})", model, exc)
            self._dense = None

    # -- query ----------------------------------------------------------------------------------

    def scores(self, query: str) -> np.ndarray:
        """Absolute relevance 0..1 of every document (fused BM25 + char n-gram + dense).

        Scores are not rescaled per query, so an unrelated query stays near 0 instead of promoting
        its least-bad document to 1.0 (``search_kpis`` relies on that for "NO MATCHING KPI").
        """
        if not self.docs:
            return np.zeros(0)
        bm25 = self._bm25(tokens(query))
        parts: list[tuple[float, np.ndarray]] = [(0.6, bm25 / (bm25 + BM25_SATURATION))]
        if self._char is not None:
            vec = self._char.transform([normalize(query)])
            parts.append((0.4, (self._char_matrix @ vec.T).toarray().ravel()))
        if self._dense is not None:
            q = self._dense.encode([query], normalize_embeddings=True)[0]
            parts.append((0.4, np.clip(self._dense_matrix @ q, 0, None)))
        fused = sum(w * s for w, s in parts) / sum(w for w, _ in parts)
        return np.where(fused > 0, fused + self._primary, 0.0)

    def score_map(self, query: str) -> dict[tuple[str, str], float]:
        """{(table id, column): relevance} for documents with any relevance."""
        s = self.scores(query)
        return {(self.docs[i][0].id, self.docs[i][1].column): float(s[i]) for i in np.nonzero(s > 0)[0]}

    def search(self, query: str, limit: int = 20, technology: str = "", operator: str = "") -> list[Hit]:
        """Best KPI columns for a free-text query, optionally limited to a technology or operator."""
        s = self.scores(query)
        hits: list[Hit] = []
        for i in np.argsort(-s):
            if s[i] <= 0 or len(hits) >= limit:
                break
            table, m, entry = self.docs[i]
            if technology and technology.upper() not in (table.technology.upper(),
                                                         infer_technology(normalize_name(m.source, m.column))):
                continue
            if operator and (table.operator or "MCI").lower() != operator.lower():
                continue
            hits.append(Hit(float(s[i]), table, m, entry))
        return hits
