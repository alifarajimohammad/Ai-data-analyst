"""Draw docs/graph_schematic.png: the LangGraph nodes, their edges and what each node uses.

    python scripts/draw_graph_schematic.py

The node edges are read from the compiled graph (src/graph/builder.py), so the picture fails loudly
when the code and the drawing disagree; positions and side panels are laid out here.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "graph_schematic.png"

# node -> (x, y, title, subtitle, colour)
NODES = {
    "__start__": (1.0, 8.6, "START", "question, language,\nprevious turn", "#e9e9e9"),
    "agent": (4.2, 8.6, "agent", "LLM + tools bound\nthinks, picks KPI/table,\nwrites SQL, finishes", "#dbe8fb"),
    "tools": (4.2, 5.6, "tools", "runs tool calls in parallel\nmax 6/turn, no repeats\nrun_sql -> evidence q1, q2…", "#dff3e4"),
    "critic": (8.4, 8.6, "critic", "self-check: rules\n(numbers, rows, NULL ranks)\n+ LLM review, chart keep/drop", "#fde9d4"),
    "finalize": (8.4, 5.6, "finalize", "report, insight tiles,\nchart (MTN yellow / MCI blue),\nevidence tables (no LLM)", "#efe3f7"),
    "excel_exporter": (8.4, 2.9, "excel_exporter", "xlsx with data + charts\n(only when rows exist)", "#f3f3f3"),
    "__end__": (12.9, 2.9, "END", "API response", "#e9e9e9"),
}
LABELS = {
    ("agent", "tools"): "tool calls",
    ("agent", "critic"): "plain text",
    ("tools", "agent"): "results",
    ("tools", "critic"): "final_answer /\nno_data / clarify",
    ("critic", "agent"): "problems → retry (max 1)",
    ("critic", "finalize"): "ok",
    ("finalize", "excel_exporter"): "has rows",
    ("finalize", "__end__"): "no data",
    ("excel_exporter", "__end__"): "",
    ("__start__", "agent"): "",
}


def compiled_edges() -> set[tuple[str, str]]:
    """Edges of the real graph (LLM, DB and catalog are not contacted)."""
    from src.config.settings import Settings
    from src.graph.builder import build_graph

    settings = Settings()
    settings.llm.api_key = settings.llm.api_key or "unused"
    graph = build_graph(settings, MagicMock())
    return {(e.source, e.target) for e in graph.get_graph().edges}


SIZES: dict[str, tuple[float, float]] = {}


def box(ax, key, x, y, w, h, color, title, sub, title_size=13):
    SIZES[key] = (w, h)
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.08,rounding_size=0.18",
                                fc=color, ec="#4a5568", lw=1.4))
    ax.text(x, y + h / 2 - 0.32, title, ha="center", va="center", fontsize=title_size, weight="bold", color="#1a202c")
    ax.text(x, y - 0.18, sub, ha="center", va="center", fontsize=8.6, color="#2d3748", linespacing=1.35)


def edge_point(center, size, toward):
    """Where the line from a box centre toward a point leaves the box."""
    (cx, cy), (w, h), (tx, ty) = center, size, toward
    dx, dy = tx - cx, ty - cy
    scale = min((w / 2 + 0.12) / abs(dx) if dx else 1e9, (h / 2 + 0.12) / abs(dy) if dy else 1e9)
    return cx + dx * scale, cy + dy * scale


def arrow(ax, a, b, label, rad=0.0, color="#2b6cb0", offset=(0.0, 0.0), label_shift=None):
    pa, pb = POS[a], POS[b]
    p1 = edge_point(pa, SIZES[a], pb)
    p2 = edge_point(pb, SIZES[b], pa)
    p1 = (p1[0] + offset[0], p1[1] + offset[1])
    p2 = (p2[0] + offset[0], p2[1] + offset[1])
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=16, lw=1.7, color=color,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2))
    if label:
        mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
        if label_shift:  # label beside the arrow, so a short arrow stays visible
            ax.text(mx + label_shift[0], my + label_shift[1], label, ha="center", va="center", fontsize=8,
                    color=color)
            return
        dx, dy = (p2[1] - p1[1]) * rad * 0.5, (p1[0] - p2[0]) * rad * 0.5
        ax.text(mx + dx, my + dy, label, ha="center", va="center", fontsize=8, color="#1a365d",
                bbox=dict(fc="white", ec="none", alpha=0.92, pad=1.2))


def link(ax, a, b):
    p1 = edge_point(POS[a], SIZES[a], POS[b])
    p2 = edge_point(POS[b], SIZES[b], POS[a])
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-", lw=1.1, color="#a0aec0", linestyle=(0, (4, 3))))


POS: dict[str, tuple[float, float]] = {}


def main() -> None:
    edges = compiled_edges()
    missing = set(LABELS) - edges
    extra = edges - set(LABELS)
    if missing or extra:
        raise SystemExit(f"Drawing out of date. Missing in graph: {missing}; not drawn: {extra}")

    fig, ax = plt.subplots(figsize=(16, 10.5))
    ax.set_xlim(-0.6, 15.6)
    ax.set_ylim(-0.4, 10.4)
    ax.axis("off")
    ax.text(7.5, 10.05, "Telecom AI Analyst — LangGraph ReAct graph with self-critique", ha="center",
            fontsize=17, weight="bold", color="#1a202c")
    ax.text(7.5, 9.62, "src/graph/builder.py  ·  nodes in src/agents/react_analyst.py  ·  tools in src/tools/telecom_toolkit.py",
            ha="center", fontsize=9.5, color="#4a5568")

    for name, (x, y, title, sub, color) in NODES.items():
        POS[name] = (x, y)
        w, h = (2.2, 1.25) if name.startswith("__") else (2.9, 1.75)
        box(ax, name, x, y, w, h, color, title, sub)

    panels = {
        "toolkit": (1.0, 4.4, 2.75, 3.1, "#f0fff4", "Tools (TelecomToolkit)",
                    "search_kpis — KPI → table/column,\nderived KPIs (PPM, market share),\n"
                    "place spellings, NOTES\nfind_places — province/city/RNC\n"
                    "describe_table · list_tables\ndata_coverage\nrun_sql — read-only guard,\n"
                    "row limit, timeout, stats"),
        "catalog": (1.0, 1.0, 2.75, 2.2, "#ebf8ff", "Semantic layer (YAML)",
                    "telecom_kpi_catalog.yaml (MCI)\noperator_catalog.yaml\n(MTN + MCI comparison)\n"
                    "units · aggregation · weights\nranges · places · NOTES"),
        "sql": (5.0, 1.0, 3.9, 2.2, "#fffaf0", "SQL Server  ALI",
                "MCI: telecom.* (45 vendor tables)\n      dbo.IRAN_PS_Province_Daily\n"
                "MTN Irancell: telecom.mtn_province_daily\nBoth: telecom.operator_compare_daily"),
        "llm": (12.9, 8.6, 4.4, 1.9, "#fff5f7", "LLMs (OpenRouter)",
                "agent: ANALYST_MODEL, reasoning off, T=0.2\n≤ ANALYST_MAX_STEPS turns\n"
                "critic: ANALYST_CRITIC_MODEL / fast model\nANALYST_CRITIC = llm | rules | off"),
        "api": (12.9, 5.6, 4.4, 1.9, "#f0f5ff", "API + React UI",
                "POST /api/analyze → graph.invoke\nreport · insight tiles · evidence tables\n"
                "interactive charts (MTN yellow / MCI blue)\nExcel + PNG downloads, e-mail"),
        "mcp": (12.9, 1.0, 4.4, 1.9, "#f7fafc", "MCP server  (python -m src.mcp_server)",
                "same six tools for any MCP client\n(stdio or --http PORT)\n"
                "the graph calls the toolkit in-process"),
    }
    for key, (x, y, w, h, color, title, sub) in panels.items():
        POS[key] = (x, y)
        box(ax, key, x, y, w, h, color, title, sub, title_size=11)

    rads: dict[tuple[str, str], float] = {}
    offsets = {("critic", "agent"): (0.0, -0.4), ("agent", "critic"): (0.0, 0.3),
               ("agent", "tools"): (0.45, 0.0), ("tools", "agent"): (-0.45, 0.0)}
    shifts = {("critic", "agent"): (0.0, -0.3), ("agent", "critic"): (0.0, 0.2),
              ("agent", "tools"): (0.62, 0.0), ("tools", "agent"): (-0.55, 0.0)}
    for (a, b), label in LABELS.items():
        color = "#c05621" if (a, b) == ("critic", "agent") else "#2b6cb0"
        arrow(ax, a, b, label, rads.get((a, b), 0.0), color, offsets.get((a, b), (0.0, 0.0)), shifts.get((a, b)))
    for a, b in (("tools", "toolkit"), ("toolkit", "catalog"), ("tools", "sql"), ("llm", "critic"),
                 ("__end__", "api"), ("mcp", "sql")):
        link(ax, a, b)
    fig.savefig(OUT, dpi=150, bbox_inches="tight", facecolor="white")
    print(f"written {OUT} ({len(edges)} edges verified against the compiled graph)")


if __name__ == "__main__":
    main()
