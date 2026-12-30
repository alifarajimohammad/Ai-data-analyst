"""Verified question library: answers the owner approved (👍) guide similar new questions.

👍 stores the question with the SQL that answered it in ``semantic/verified_examples.yaml``; a new
question gets the 2-3 most similar examples in its first prompt, so it reuses the approved tables,
filters and method. 👎 with a comment goes to ``semantic/feedback_candidates.yaml`` for the owner to turn
into a rule in ``kpi_routing.yaml`` by hand: nothing is learned from a 👎 automatically.
Demo mode keeps its own files under ``semantic/demo/`` so synthetic and real examples never mix.
"""

from __future__ import annotations

import math
import threading
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from src.semantic.retriever import tokens

SEMANTIC_DIR = Path(__file__).resolve().parents[2] / "semantic"
EXAMPLES_FILE = "verified_examples.yaml"
CANDIDATES_FILE = "feedback_candidates.yaml"
MIN_SIMILARITY = 0.45  # idf-weighted word overlap an example needs to be shown (0..1)


class VerifiedLibrary:
    """Approved examples plus 👎 candidates, stored as reviewable YAML."""

    def __init__(self, folder: Path) -> None:
        self.examples_path = folder / EXAMPLES_FILE
        self.candidates_path = folder / CANDIDATES_FILE
        self._lock = threading.Lock()
        self.examples: list[dict[str, Any]] = self._read(self.examples_path)

    @staticmethod
    def _read(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception as exc:  # a hand edit broke the file: run without examples
            logger.warning("Could not read {}: {}", path, exc)
            return []
        return [e for e in data.get("items") or [] if isinstance(e, dict) and e.get("question")]

    @staticmethod
    def _write(path: Path, items: list[dict[str, Any]], header: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump({"items": items}, allow_unicode=True, sort_keys=False, width=110)
        path.write_text(header + text, encoding="utf-8")

    def approve(self, answer: dict[str, Any], user: str = "") -> dict[str, Any]:
        """👍: save the question and its SQL; the same question approved again replaces the older entry."""
        if not str(answer.get("sql") or "").strip():
            raise ValueError("Only answers backed by SQL can be verified.")
        entry = {
            "id": uuid.uuid4().hex[:10],
            "question": str(answer["question"]).strip(),
            "language": answer.get("language", "en"),
            "mode": answer.get("mode", "standard"),
            "headline": str(answer.get("headline") or "")[:300],
            "sql": str(answer["sql"]).strip(),
            "approved_by": user,
            "approved_at": datetime.now().isoformat(timespec="seconds"),
        }
        key = " ".join(tokens(entry["question"]))
        with self._lock:
            self.examples = [e for e in self.examples if " ".join(tokens(e["question"])) != key] + [entry]
            self._write(self.examples_path, self.examples,
                        "# Verified questions (👍 in the UI). Hand edits are fine: delete an item to forget it.\n")
        return entry

    def reject(self, answer: dict[str, Any], comment: str, user: str = "") -> dict[str, Any]:
        """👎: keep the question, SQL and comment as a candidate rule for the owner to review."""
        entry = {
            "id": uuid.uuid4().hex[:10],
            "question": str(answer.get("question") or "").strip(),
            "comment": comment.strip(),
            "mode": answer.get("mode", "standard"),
            "headline": str(answer.get("headline") or "")[:300],
            "sql": str(answer.get("sql") or "").strip(),
            "reported_by": user,
            "reported_at": datetime.now().isoformat(timespec="seconds"),
            "status": "open",
        }
        with self._lock:
            items = self._read(self.candidates_path) + [entry]
            self._write(self.candidates_path, items,
                        "# 👎 answers with the user's comment. Review, add a rule to kpi_routing.yaml, set status: done.\n")
        return entry

    def similar(self, question: str, k: int = 3) -> list[dict[str, Any]]:
        """The k approved examples sharing most of the question's words (rare words count more)."""
        examples = list(self.examples)
        query = set(tokens(question))
        if not examples or not query:
            return []
        bags = [set(tokens(e["question"])) for e in examples]
        df = Counter(t for bag in bags for t in bag)
        idf = {t: math.log(1 + (len(bags) + 1) / (df.get(t, 0) + 0.5)) for t in query}
        total = sum(idf.values())
        scored = []
        for example, bag in zip(examples, bags):
            if not bag:
                continue
            shared = query & bag
            # share of the question's weighted words, damped when the example has many words the question lacks
            score = sum(idf[t] for t in shared) / total * (len(shared) / len(bag)) ** 0.5
            if score >= MIN_SIMILARITY:
                scored.append((score, example))
        scored.sort(key=lambda s: -s[0])
        return [e for _, e in scored[:k]]


_SHARED: dict[str, VerifiedLibrary] = {}


def shared_library(demo: bool = False, folder: Path | None = None) -> VerifiedLibrary:
    """One library per folder, shared by the graph (reads) and the API (👍/👎 writes)."""
    path = folder or (SEMANTIC_DIR / "demo" if demo else SEMANTIC_DIR)
    key = str(path)
    if key not in _SHARED:
        _SHARED[key] = VerifiedLibrary(path)
    return _SHARED[key]


def examples_block(examples: list[dict[str, Any]]) -> str:
    """Prompt block for the agent's first turn."""
    if not examples:
        return ""
    parts = ["VERIFIED EXAMPLES - similar questions the owner approved, with the SQL that answered them correctly.",
             "Reuse their tables, filters and method when the new question asks the same thing; change place, date,",
             "KPI or grain to fit the new question. Never copy numbers from them; run the SQL yourself."]
    for i, e in enumerate(examples, 1):
        parts.append(f"[{i}] Q: {e['question']}\nSQL:\n{e['sql']}")
    return "\n".join(parts)
