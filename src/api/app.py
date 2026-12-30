"""FastAPI adapter for the existing LangGraph analyst pipeline."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from src.config.settings import Settings
from src.db.connection import DatabasePool
from src.db.introspect import SchemaIntrospector
from src.graph.builder import build_graph
from src.graph.state import AnalystState, Intent
from src.observability import configure_observability, create_session_callbacks, flush_callbacks
from src.semantic.catalog import load_catalog, validate_catalog_tables
from src.semantic.kpi_names import column_labels
from src.semantic.retriever import KpiRetriever, shared_retriever
from src.semantic.telecom import demo_mode, load_telecom_catalog
from src.semantic.verified import shared_library
from src.services.conversation_store import ConversationStore
from src.services.email_sender import send_report_email
from src.utils.greeting import greeting_reply, is_greeting
from src.utils.language import detect_language

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class AnalysisRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex, max_length=100)
    previous_intent: dict[str, Any] | None = None
    user_id: str = Field(default="local-user", min_length=1, max_length=200)
    mode: Literal["quick", "standard", "deep"] = "standard"


class FeedbackRequest(BaseModel):
    answer_id: str = Field(min_length=1, max_length=64)
    vote: Literal["up", "down"]
    comment: str = Field(default="", max_length=2_000)
    user_id: str = Field(default="local-user", min_length=1, max_length=200)


RECENT_ANSWERS = 500  # answers kept in memory for a later 👍 / 👎


class EmailReportRequest(BaseModel):
    recipient: str = Field(min_length=3, max_length=320)
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=10_000)
    attachments: list[str] = Field(default_factory=list, max_length=10)


def _json_value(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return _json_value(value.model_dump(mode="python"))
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _artifact_url(path_value: str) -> str:
    if not path_value:
        return ""
    path = Path(path_value)
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    return f"/api/artifacts/{path.name}"


def _serialize_result(result: dict[str, Any], elapsed: float) -> dict[str, Any]:
    query_result = _json_value(result.get("query_result") or {})
    intent = _json_value(result.get("intent") or {})
    charts = []
    for chart in result.get("charts") or []:
        data = _json_value(chart)
        data["url"] = _artifact_url(data.get("path", ""))
        data.pop("path", None)
        charts.append(data)

    insight = _json_value(result.get("insight") or {})
    for table in insight.get("tables") or []:
        # readable headers for every evidence table (analyst, ranking, inventory)
        table.setdefault("column_labels", column_labels(table.get("columns") or [], result.get("language", "en")))
    return {
        "report": result.get("report", ""),
        "insight": insight,
        "follow_ups": _json_value(result.get("follow_ups") or []),
        "language": result.get("language", "en"),
        "elapsed": round(elapsed, 3),
        "intent": intent,
        "checks": _json_value(result.get("checks") or []),
        "query_result": query_result,
        "charts": charts,
        "clarification": _json_value(result.get("clarification")) if result.get("clarification") else None,
        "excel_url": _artifact_url(result.get("excel_path", "")),
        "errors": _json_value(result.get("errors") or []),
        "failed": bool(result.get("failed", False)),
        "is_greeting": bool(result.get("is_greeting", False)),
        "mode": result.get("mode", "standard"),
    }


def _run_analysis(app: FastAPI, payload: AnalysisRequest) -> dict[str, Any]:
    language = detect_language(payload.question)
    started = time.perf_counter()
    if is_greeting(payload.question, language):
        return _serialize_result(
            {"report": greeting_reply(language), "language": language, "is_greeting": True, "mode": payload.mode},
            time.perf_counter() - started,
        )

    previous_intent = None
    if payload.previous_intent:
        previous_intent = Intent.model_validate(payload.previous_intent)
    initial_state = AnalystState(
        question=payload.question.strip(),
        language=language,
        mode=payload.mode,
        previous_intent=previous_intent,
    )
    callbacks = create_session_callbacks(app.state.obs_manager, session_id=payload.session_id)
    config = {"callbacks": callbacks} if callbacks else {}
    try:
        result = app.state.graph.invoke(initial_state, config=config)
        serialized = _serialize_result(result, time.perf_counter() - started)
        _remember_answer(app, payload, serialized)
        store = getattr(app.state, "conversation_store", None)
        if store:
            try:
                store.save_turn(payload.session_id, payload.user_id, payload.question.strip(), serialized)
            except Exception as exc:
                serialized["errors"].append(f"Conversation history was not saved: {type(exc).__name__}")
        return serialized
    finally:
        flush_callbacks(app.state.obs_manager, callbacks)


def _validate_telecom_catalog(settings: Settings, pool: DatabasePool) -> tuple[Any, list[str]]:
    """Load the telecom catalog and compare it with the live ``telecom`` schema."""
    if not settings.analyst.enabled:
        return None, []
    try:
        catalog = load_telecom_catalog(settings.analyst.catalog_path or None)
        rows, _ = pool.execute_query(
            "SELECT TABLE_NAME, COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = 'telecom'",
            max_rows=100_000,
        )
        live: dict[str, set[str]] = {}
        for row in rows:
            live.setdefault(row["TABLE_NAME"], set()).add(row["COLUMN_NAME"])
        return catalog, catalog.validate_against(live)
    except Exception as exc:
        return None, [f"{type(exc).__name__}: {exc}"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.init_error = None
    pool = None
    try:
        settings = Settings()
        settings.output_dir = str((PROJECT_ROOT / settings.output_dir).resolve())
        Path(settings.output_dir).mkdir(parents=True, exist_ok=True)
        pool = DatabasePool(settings.database)
        pool.open()
        obs_manager = configure_observability(settings)
        app.state.settings = settings
        app.state.pool = pool
        app.state.obs_manager = obs_manager
        app.state.graph = build_graph(settings, pool, obs_manager)
        catalog = load_catalog()
        table_info = SchemaIntrospector(pool, include_tables=list(catalog["tables"])).get_tables()
        available = {table.name: [column.name for column in table.columns] for table in table_info}
        app.state.semantic_catalog = catalog
        app.state.semantic_errors = validate_catalog_tables(available)
        app.state.telecom_catalog, app.state.telecom_errors = _validate_telecom_catalog(settings, pool)
        try:
            app.state.conversation_store = ConversationStore(pool)
            app.state.conversation_store.ensure_schema()
        except Exception:
            app.state.conversation_store = None
    except Exception as exc:
        app.state.init_error = f"{type(exc).__name__}: {exc}"
    yield
    if pool is not None:
        pool.close()


app = FastAPI(
    title="AI Data Analyst API",
    version="1.0.0",
    description="Natural-language analytics over the existing LangGraph pipeline.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health(request: Request) -> dict[str, Any]:
    error = request.app.state.init_error
    semantic_errors = getattr(request.app.state, "semantic_errors", [])
    telecom = getattr(request.app.state, "telecom_catalog", None)
    telecom_errors = getattr(request.app.state, "telecom_errors", [])
    return {
        "status": "degraded" if error else "ok",
        "ready": not error,
        "error": error,
        "data_mode": "demo" if demo_mode() else "real",
        "semantic_catalog": {
            "loaded": bool(getattr(request.app.state, "semantic_catalog", None)),
            "valid": not semantic_errors,
            "errors": semantic_errors,
        },
        "telecom_catalog": {
            "loaded": telecom is not None,
            "summary": telecom.summary() if telecom is not None else None,
            "valid": telecom is not None and not telecom_errors,
            "errors": telecom_errors[:50],
        },
    }


@app.get("/api/network/overview")
def network_overview(request: Request) -> dict[str, Any]:
    """Network inventory at a glance (from the validated telecom catalog, no database call)."""
    catalog = getattr(request.app.state, "telecom_catalog", None)
    if catalog is None:
        try:
            catalog = load_telecom_catalog()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Telecom catalog unavailable: {exc}") from exc
    return catalog.network_overview()


@app.get("/api/semantic/catalog")
def semantic_catalog(request: Request) -> dict[str, Any]:
    catalog = getattr(request.app.state, "semantic_catalog", None) or load_catalog()
    return {
        "version": catalog["version"],
        "status": catalog["status"],
        "database": catalog["database"],
        "dimensions": catalog["dimensions"],
        "tables": catalog["tables"],
        "kpis": catalog["kpis"],
        "metrics": catalog.get("metrics", {}),
        "relationships": catalog.get("relationships", []),
        "validation_errors": getattr(request.app.state, "semantic_errors", []),
    }


@app.get("/api/semantic/search")
def semantic_search(q: str, request: Request) -> dict[str, Any]:
    query = q.strip().casefold()
    if not query:
        return {"matches": []}
    catalog = getattr(request.app.state, "semantic_catalog", None) or load_catalog()
    matches = []
    for kind in ("tables", "kpis", "metrics", "dimensions"):
        for key, definition in catalog.get(kind, {}).items():
            if query in f"{key} {definition}".casefold():
                matches.append({"kind": kind[:-1], "id": key, "definition": definition})
    return {"matches": matches[:50]}


def _remember_answer(app: FastAPI, payload: AnalysisRequest, serialized: dict[str, Any]) -> None:
    """Keep what a 👍 would save (question + SQL) under an id the UI sends back with the vote."""
    if serialized.get("failed") or serialized.get("clarification"):
        return
    answer_id = uuid.uuid4().hex
    recent = getattr(app.state, "recent_answers", None)
    if recent is None:
        recent = app.state.recent_answers = OrderedDict()
    recent[answer_id] = {
        "question": payload.question.strip(),
        "language": serialized.get("language", "en"),
        "mode": serialized.get("mode", "standard"),
        "headline": (serialized.get("report") or "").strip().splitlines()[0] if serialized.get("report") else "",
        "sql": (serialized.get("intent") or {}).get("sql", ""),
    }
    while len(recent) > RECENT_ANSWERS:
        recent.popitem(last=False)
    serialized["answer_id"] = answer_id


def _kpi_retriever(app: FastAPI) -> KpiRetriever:
    retriever = getattr(app.state, "kpi_retriever", None)
    if retriever is None:
        catalog = getattr(app.state, "telecom_catalog", None) or load_telecom_catalog()
        retriever = app.state.kpi_retriever = shared_retriever(catalog)  # same index as the graph's toolkit
    return retriever


@app.get("/api/kpis/search")
def kpi_search(q: str, request: Request, technology: str = "", limit: int = 10) -> dict[str, Any]:
    """KPI dictionary: canonical KPIs matching a free-text question (EN/FA), with meaning and source columns."""
    query = q.strip()
    if not query:
        return {"kpis": []}
    retriever = _kpi_retriever(request.app)
    groups: dict[str, dict[str, Any]] = {}
    for hit in retriever.search(query, limit=120, technology=technology):
        entry, table, m = hit.entry, hit.table, hit.metric
        key = entry.id if entry else f"{table.id}.{m.column}"
        group = groups.get(key)
        if group is None:
            if len(groups) >= max(1, min(limit, 30)):
                continue
            group = groups[key] = {
                "id": key,
                "name": entry.name if entry else m.source,
                "name_fa": entry.name_fa if entry else "",
                "abbr": list(entry.abbr) if entry else [],
                "definition": entry.definition if entry else "",
                "formula": entry.formula if entry else "",
                "better": (entry.better if entry else "") or m.better,
                "related": [r.name for r in retriever.glossary.related(entry)] if entry else [],
                "score": round(hit.score, 3),
                "columns": [],
            }
        if len(group["columns"]) < 8:
            cov = table.coverage
            group["columns"].append({
                "table": table.physical, "column": m.column, "source": m.source, "technology": table.technology,
                "vendor": table.vendor, "grain": table.entity, "time_grain": table.time_grain,
                "operator": table.operator or "MCI", "unit": m.unit, "aggregation": m.aggregation,
                "date_from": str(cov.get("date_from") or ""), "date_to": str(cov.get("date_to") or ""),
            })
    return {"kpis": list(groups.values())}


@app.get("/api/conversations")
def conversations(request: Request, user_id: str = "local-user") -> dict[str, Any]:
    store = getattr(request.app.state, "conversation_store", None)
    return {"sessions": store.sessions(user_id) if store else [], "persistent": bool(store)}


@app.get("/api/conversations/{session_id}")
def conversation(session_id: str, request: Request, user_id: str = "local-user") -> dict[str, Any]:
    store = getattr(request.app.state, "conversation_store", None)
    if not store:
        return {"messages": [], "persistent": False}
    return {"messages": store.messages(session_id, user_id), "persistent": True}


@app.post("/api/analyze")
async def analyze(payload: AnalysisRequest, request: Request) -> dict[str, Any]:
    if request.app.state.init_error:
        raise HTTPException(status_code=503, detail=request.app.state.init_error)
    try:
        return await asyncio.to_thread(_run_analysis, request.app, payload)
    except Exception as exc:
        message = str(exc).lower()
        connection_error = any(
            key in message
            for key in ("connection", "connect", "timeout", "timed out", "ssl", "proxy", "eof")
        )
        detail = (
            "Could not reach the data or language-model service. Check the database and proxy."
            if connection_error
            else f"Analysis failed: {type(exc).__name__}: {exc}"
        )
        raise HTTPException(status_code=500, detail=detail) from exc


@app.post("/api/feedback")
def feedback(payload: FeedbackRequest, request: Request) -> dict[str, Any]:
    """👍 saves the question + SQL as a verified example; 👎 + comment becomes a candidate rule for review."""
    answer = (getattr(request.app.state, "recent_answers", None) or {}).get(payload.answer_id)
    if answer is None:
        raise HTTPException(status_code=404, detail="This answer is no longer in memory (the API restarted). Ask again.")
    library = shared_library(demo=demo_mode())
    try:
        if payload.vote == "up":
            entry = library.approve(answer, payload.user_id)
        else:
            if not payload.comment.strip():
                raise HTTPException(status_code=422, detail="Say what was wrong so the rule can be fixed.")
            entry = library.reject(answer, payload.comment, payload.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"saved": payload.vote, "id": entry["id"]}


@app.get("/api/verified")
def verified(request: Request) -> dict[str, Any]:
    """Approved examples (👍) the analyst uses as guidance."""
    library = shared_library(demo=demo_mode())
    return {"examples": [{k: e.get(k) for k in ("id", "question", "mode", "approved_by", "approved_at")}
                         for e in library.examples]}


@app.post("/api/email/send-report")
async def email_report(payload: EmailReportRequest, request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    try:
        await asyncio.to_thread(
            send_report_email,
            settings.email,
            Path(settings.output_dir),
            payload.recipient,
            payload.subject,
            payload.message,
            payload.attachments,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Email delivery failed: {type(exc).__name__}") from exc
    return {"sent": True}


@app.get("/api/artifacts/{filename}")
def artifact(filename: str, request: Request) -> FileResponse:
    if filename != Path(filename).name:
        raise HTTPException(status_code=400, detail="Invalid artifact name")
    settings = getattr(request.app.state, "settings", None)
    output_dir = Path(settings.output_dir) if settings else PROJECT_ROOT / "output"
    path = (output_dir / filename).resolve()
    if path.parent != output_dir.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")
    return FileResponse(path, filename=path.name)
