"""Draw docs/graph_schematic_stylish.png: a modern dark-themed architecture diagram.

    python scripts/draw_graph_stylish.py
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from matplotlib.colors import LinearSegmentedColormap

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "graph_schematic_stylish.png"

# ── palette ──────────────────────────────────────────────────────────────────
BG = "#080b14"
BG2 = "#0c1020"
CARD = "#101832"
CARD_LIGHT = "#141e3a"
BORDER = "#1c2848"
TEXT = "#e8eaf0"
TEXT_DIM = "#8090b8"
TEXT_FAINT = "#3e4c70"

CYAN = "#22d3ee"
PURPLE = "#a78bfa"
ORANGE = "#fb923c"
GREEN = "#34d399"
PINK = "#f472b6"
YELLOW = "#fbbf24"
BLUE = "#60a5fa"
RED = "#f87171"

GLOW_ALPHA = 0.35

# ── figure ───────────────────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(24, 15), dpi=180)
fig.patch.set_facecolor(BG)
ax.set_facecolor(BG)
ax.set_xlim(-0.5, 19.5)
ax.set_ylim(-1.5, 13.2)
ax.axis("off")

# ── background decoration ────────────────────────────────────────────────────
# Large ambient glow circles
for cx, cy, r, c, a in [
    (4, 9, 3.2, CYAN, 0.03),
    (10, 8, 2.8, PURPLE, 0.03),
    (14, 3, 3.5, BLUE, 0.025),
    (2, 3, 2.5, GREEN, 0.02),
]:
    circle = plt.Circle((cx, cy), r, facecolor=c, edgecolor="none", alpha=a, zorder=0)
    ax.add_patch(circle)

# Subtle grid dots
for x in np.arange(0, 19.5, 0.8):
    for y in np.arange(-1, 13.2, 0.8):
        ax.plot(x, y, ".", color="#1a2240", markersize=0.4, alpha=0.3, zorder=0)


# ── helpers ──────────────────────────────────────────────────────────────────
def draw_glow_card(ax, x, y, w, h, fill, border, glow_color, glow_alpha=GLOW_ALPHA):
    """Card with outer glow effect."""
    glow = FancyBboxPatch(
        (x - 0.12, y - 0.12), w + 0.24, h + 0.24,
        boxstyle="round,pad=0.15",
        facecolor=glow_color, edgecolor="none", alpha=glow_alpha * 0.4, zorder=1,
    )
    ax.add_patch(glow)
    # inner subtle glow
    glow2 = FancyBboxPatch(
        (x - 0.06, y - 0.06), w + 0.12, h + 0.12,
        boxstyle="round,pad=0.12",
        facecolor=glow_color, edgecolor="none", alpha=glow_alpha * 0.25, zorder=1,
    )
    ax.add_patch(glow2)
    card = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.12",
        facecolor=fill, edgecolor=border, linewidth=1.0, zorder=2,
    )
    ax.add_patch(card)


def draw_accent_bar(ax, x, y, w, color, zorder=3):
    """Top accent stripe on a card."""
    bar = FancyBboxPatch(
        (x + 0.15, y), w - 0.30, 0.05,
        boxstyle="round,pad=0.01",
        facecolor=color, edgecolor="none", alpha=0.9, zorder=zorder,
    )
    ax.add_patch(bar)


def draw_dot(ax, cx, cy, r, color, alpha=0.85, zorder=3):
    circle = plt.Circle((cx, cy), r, facecolor=color, edgecolor="none",
                        alpha=alpha, zorder=zorder)
    ax.add_patch(circle)


def draw_node(ax, x, y, w, h, title, subtitle, accent, glow,
              title_size=11, sub_size=7.2, zorder=3):
    draw_glow_card(ax, x, y, w, h, CARD, BORDER, glow)
    draw_accent_bar(ax, x, y + h - 0.1, w, accent, zorder + 1)

    cx = x + w / 2

    # colored dot
    draw_dot(ax, x + 0.22, y + h - 0.38, 0.09, accent, zorder=zorder + 2)

    # title
    ax.text(cx + 0.08, y + h - 0.38, title,
            ha="center", va="center", fontsize=title_size, fontweight="bold",
            color=accent, zorder=zorder + 2)

    # subtitle
    ax.text(cx, y + h / 2 - 0.18, subtitle,
            ha="center", va="top", fontsize=sub_size, color=TEXT_DIM,
            zorder=zorder + 2, linespacing=1.5)


def draw_side_panel(ax, x, y, w, h, title, content, accent, glow,
                    title_size=9, content_size=6.8, zorder=3):
    draw_glow_card(ax, x, y, w, h, CARD_LIGHT, BORDER, glow)
    draw_accent_bar(ax, x, y + h - 0.1, w, accent, zorder + 1)

    cx = x + w / 2
    draw_dot(ax, x + 0.18, y + h - 0.35, 0.07, accent, zorder=zorder + 2)

    ax.text(cx + 0.05, y + h - 0.35, title,
            ha="center", va="center", fontsize=title_size, fontweight="bold",
            color=accent, zorder=zorder + 2)

    ax.text(cx, y + h - 0.6, content,
            ha="center", va="top", fontsize=content_size, color=TEXT_DIM,
            zorder=zorder + 2, linespacing=1.5)


def draw_arrow(ax, x1, y1, x2, y2, color, label="", label_pos="mid",
               label_color=None, lw=1.6, ls="solid", style="-|>",
               connectionstyle="arc3,rad=0", label_offset=0.22, fontsize=6.5):
    arr = FancyArrowPatch(
        (x1, y1), (x2, y2),
        arrowstyle=style, mutation_scale=15,
        linewidth=lw, color=color, alpha=0.8,
        linestyle=ls,
        connectionstyle=connectionstyle,
        zorder=4,
    )
    ax.add_patch(arr)
    if label:
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if label_pos == "above":
            my += label_offset
        elif label_pos == "below":
            my -= label_offset
        elif label_pos == "left":
            mx -= label_offset * 1.5
        elif label_pos == "right":
            mx += label_offset * 1.5
        ax.text(mx, my, label, ha="center", va="center", fontsize=fontsize,
                color=label_color or color, fontweight="bold",
                zorder=5, alpha=0.9,
                bbox=dict(boxstyle="round,pad=0.18", facecolor=BG,
                          edgecolor="none", alpha=0.8))


def draw_flow_band(ax, x1, y1, x2, y2, color, alpha=0.12, width=0.25):
    """Draw a soft flow band between two points."""
    dx, dy = x2 - x1, y2 - y1
    length = (dx**2 + dy**2) ** 0.5
    if length == 0:
        return
    nx, ny = -dy / length * width, dx / length * width
    verts = [
        (x1 + nx, y1 + ny),
        (x2 + nx, y2 + ny),
        (x2 - nx, y2 - ny),
        (x1 - nx, y1 - ny),
    ]
    from matplotlib.patches import Polygon
    poly = Polygon(verts, facecolor=color, edgecolor="none", alpha=alpha, zorder=1)
    ax.add_patch(poly)


# ── title banner ─────────────────────────────────────────────────────────────
# Main banner with gradient feel
banner_bg = FancyBboxPatch((1.5, 11.5), 16.5, 1.1, boxstyle="round,pad=0.25",
                            facecolor="#0e1630", edgecolor=BORDER, linewidth=1.2,
                            alpha=0.95, zorder=6)
ax.add_patch(banner_bg)

# Accent line under title
accent_line = FancyBboxPatch((5.5, 12.35), 8.5, 0.04, boxstyle="round,pad=0.01",
                              facecolor=CYAN, edgecolor="none", alpha=0.7, zorder=7)
ax.add_patch(accent_line)

ax.text(9.75, 12.15, "TELECOM AI ANALYST",
        ha="center", va="center", fontsize=22, fontweight="bold",
        color=TEXT, zorder=7,
        path_effects=[pe.withStroke(linewidth=1.5, foreground=CYAN, alpha=0.15)])

ax.text(9.75, 11.72,
        "LangGraph ReAct Agent   ·   Self-Critique Loop   ·   Bilingual (فارسی / English)",
        ha="center", va="center", fontsize=9.5, color=TEXT_DIM, zorder=7, alpha=0.9)

# ── architecture subtitle ────────────────────────────────────────────────────
ax.text(9.75, 11.15,
        "src/graph/builder.py    ·    nodes in src/agents/react_analyst.py    ·    tools in src/tools/telecom_toolkit.py",
        ha="center", va="center", fontsize=7.5, color=TEXT_FAINT, zorder=5, style="italic")

# ── layer labels on left side ────────────────────────────────────────────────
for ly, llabel, lcolor in [
    (9.6, "AGENT LAYER", CYAN),
    (6.3, "PROCESSING", GREEN),
    (3.5, "OUTPUT", PURPLE),
]:
    ax.text(-0.15, ly, llabel, ha="center", va="center", fontsize=6.5,
            color=lcolor, fontweight="bold", rotation=90, alpha=0.5, zorder=3)

# ── row 1: START, agent, critic, LLMs ───────────────────────────────────────
row1_y = 8.5
nw, nh = 2.4, 1.55

# START
draw_node(ax, 0.5, row1_y, nw, nh, "START",
          "question, language,\nprevious turn",
          TEXT_DIM, "#2a3550", title_size=10)

# agent (main hero node)
draw_node(ax, 3.7, row1_y, 2.6, 1.65, "agent",
          "LLM + tools bound\nthinks, picks KPI/table,\nwrites SQL, finishes",
          CYAN, "#22d3ee", title_size=13, sub_size=7.5)

# critic
draw_node(ax, 7.5, row1_y, 2.6, 1.65, "critic",
          "self-check: rules\n(numbers, rows, NULL ranks)\n+ LLM review, chart keep/drop",
          ORANGE, "#fb923c", title_size=13, sub_size=7.5)

# LLMs side panel
draw_side_panel(ax, 11.2, row1_y + 0.1, 3.8, 1.45,
                "LLMs (OpenRouter)",
                "agent: ANALYST_MODEL, T=0.2\n≤ ANALYST_MAX_STEPS turns\ncritic: ANALYST_CRITIC_MODEL\nANALYST_CRITIC = llm | rules | off",
                PINK, "#f472b6", title_size=10, content_size=7)

# ── row 2: tools, finalize, API+React ────────────────────────────────────────
row2_y = 5.2

# tools
draw_node(ax, 3.7, row2_y, 2.6, 1.55, "tools",
          "runs tool calls in parallel\nmax 6/turn, no repeats\nrun_sql → evidence q1, q2…",
          GREEN, "#34d399", title_size=13, sub_size=7.5)

# finalize
draw_node(ax, 7.5, row2_y, 2.6, 1.55, "finalize",
          "report, insight tiles,\nchart (MTN yellow / MCI blue)\nevidence tables (no LLM)",
          PURPLE, "#a78bfa", title_size=13, sub_size=7.5)

# API + React UI side panel
draw_side_panel(ax, 11.2, row2_y + 0.1, 3.8, 1.45,
                "API + React UI",
                "POST /api/analyze → graph.invoke\nreport · insight tiles · evidence\ncharts (MTN yellow / MCI blue)\nExcel + PNG downloads, e-mail",
                BLUE, "#60a5fa", title_size=10, content_size=7)

# ── row 3: excel_exporter, END ───────────────────────────────────────────────
row3_y = 2.0

# excel_exporter
draw_node(ax, 7.5, row3_y, 2.6, 1.45, "excel_exporter",
          "xlsx with data + charts\n(only when rows exist)",
          TEXT_DIM, "#3e4c70", title_size=10, sub_size=7.5)

# END (terminal node)
draw_glow_card(ax, 12.5, row3_y + 0.1, 1.8, 1.25, CARD, BORDER, "#3e4c70")
draw_accent_bar(ax, 12.5, row3_y + 1.25, 1.8, TEXT_DIM)
ax.text(13.4, row3_y + 0.95, "END",
        ha="center", va="center", fontsize=14, fontweight="bold",
        color=TEXT, zorder=4)
ax.text(13.4, row3_y + 0.52, "API response",
        ha="center", va="center", fontsize=8, color=TEXT_DIM, zorder=4)

# ── side panels (left column) ────────────────────────────────────────────────
# Tools panel
draw_side_panel(ax, 0.3, row2_y - 0.55, 2.9, 2.45,
                "Tools (TelecomToolkit)",
                "search_kpis — KPI → table/column\nderived KPIs (PPM, market share)\nplace spellings, NOTES\nfind_places — province/city/RNC\ndescribe_table · list_tables\ndata_coverage\nrun_sql — read-only guard,\nrow limit, timeout, stats",
                GREEN, "#34d399", title_size=9, content_size=6.5)

# Semantic layer panel
draw_side_panel(ax, 0.3, row3_y - 0.55, 2.9, 1.95,
                "Semantic layer (YAML)",
                "telecom_kpi_catalog.yaml (MCI)\noperator_catalog.yaml\n(MTN + MCI comparison)\nunits · aggregation · weights\nranges · places · NOTES",
                BLUE, "#60a5fa", title_size=9, content_size=6.5)

# SQL Server panel
draw_side_panel(ax, 3.7, row3_y - 0.55, 3.2, 1.95,
                "SQL Server  ALI",
                "MCI: telecom.* (45 vendor tables)\ndbo.IRAN_PS_Province_Daily\nMTN Irancell: telecom.mtn_province_daily\nBoth: telecom.operator_compare_daily",
                YELLOW, "#fbbf24", title_size=9, content_size=6.5)

# MCP server panel
draw_side_panel(ax, 11.2, row3_y - 0.55, 3.8, 1.95,
                "MCP server",
                "same six tools for any MCP client\n(stdio or --http PORT)\nthe graph calls the toolkit in-process",
                PINK, "#f472b6", title_size=9, content_size=6.5)

# ── flow bands (soft directional hints) ─────────────────────────────────────
draw_flow_band(ax, 4.4, row1_y - 0.05, 4.4, row2_y + 1.55 + 0.05, CYAN, 0.08, 0.35)
draw_flow_band(ax, 5.0, row2_y + 1.55 + 0.05, 5.0, row1_y - 0.05, GREEN, 0.08, 0.35)

# ── arrows ───────────────────────────────────────────────────────────────────

# START -> agent
draw_arrow(ax, 0.5 + nw + 0.02, row1_y + 0.8, 3.7 - 0.02, row1_y + 0.8,
           TEXT_DIM, lw=1.4)

# agent -> tools (down)
draw_arrow(ax, 4.4, row1_y - 0.02, 4.4, row2_y + 1.55 + 0.02,
           CYAN, "tool calls", label_pos="right", label_color=CYAN,
           label_offset=0.35, fontsize=6.5)

# tools -> agent (up)
draw_arrow(ax, 5.15, row2_y + 1.55 + 0.02, 5.15, row1_y - 0.02,
           GREEN, "results", label_pos="left", label_color=GREEN,
           label_offset=0.35, fontsize=6.5)

# agent -> critic (right)
draw_arrow(ax, 3.7 + 2.6 + 0.02, row1_y + 0.95, 7.5 - 0.02, row1_y + 0.95,
           CYAN, "plain text", label_pos="above", label_color=CYAN, fontsize=6.5)

# critic -> agent (left, problems -> retry)
draw_arrow(ax, 7.5 - 0.02, row1_y + 0.58, 3.7 + 2.6 + 0.02, row1_y + 0.58,
           ORANGE, "problems → retry (max 1)", label_pos="below",
           label_color=ORANGE, fontsize=6.5)

# tools -> critic (diagonal)
draw_arrow(ax, 3.7 + 2.6 - 0.1, row2_y + 1.55 - 0.15, 7.5 + 0.35, row1_y - 0.02,
           GREEN, "final_answer /\nno_data / clarify",
           label_pos="right", label_color=GREEN, label_offset=0.55, fontsize=6,
           connectionstyle="arc3,rad=-0.2")

# critic -> finalize (down)
draw_arrow(ax, 8.8, row1_y - 0.02, 8.8, row2_y + 1.55 + 0.02,
           ORANGE, "ok", label_pos="right", label_color=ORANGE,
           label_offset=0.3, fontsize=6.5)

# finalize -> excel_exporter (down)
draw_arrow(ax, 8.65, row2_y - 0.02, 8.65, row3_y + 1.45 + 0.02,
           PURPLE, "has rows", label_pos="right", label_color=PURPLE,
           label_offset=0.35, fontsize=6.5)

# finalize -> END (right-down)
draw_arrow(ax, 7.5 + 2.6 + 0.02, row2_y + 0.2, 12.5 - 0.02, row3_y + 1.25,
           PURPLE, "no data", label_pos="above", label_color=PURPLE,
           fontsize=6.5, connectionstyle="arc3,rad=0.15")

# excel_exporter -> END (right)
draw_arrow(ax, 7.5 + 2.6 + 0.02, row3_y + 0.75, 12.5 - 0.02, row3_y + 0.75,
           TEXT_DIM, lw=1.3)

# ── dashed connection lines ──────────────────────────────────────────────────
# Tools panel -> tools node
draw_arrow(ax, 0.3 + 2.9 + 0.02, row2_y + 0.85, 3.7 - 0.02, row2_y + 0.85,
           GREEN, ls=(0, (5, 3)), lw=1.0, style="-")

# Semantic layer -> Tools panel (vertical)
draw_arrow(ax, 1.75, row3_y - 0.55 + 1.95 + 0.02, 1.75, row2_y - 0.55 - 0.02,
           BLUE, ls=(0, (5, 3)), lw=1.0, style="-")

# SQL Server -> tools (diagonal up-left)
draw_arrow(ax, 4.5, row3_y - 0.55 + 1.95 + 0.02, 4.2, row2_y - 0.02,
           YELLOW, ls=(0, (5, 3)), lw=1.0, style="-")

# LLMs -> agent (long horizontal)
draw_arrow(ax, 11.2 - 0.02, row1_y + 0.82, 3.7 + 2.6 + 0.02, row1_y + 0.82,
           PINK, ls=(0, (5, 3)), lw=0.9, style="-")

# API -> END (vertical)
draw_arrow(ax, 13.1, row2_y + 0.1 - 0.02, 13.4, row3_y + 1.35 + 0.02,
           BLUE, ls=(0, (5, 3)), lw=1.0, style="-")

# MCP -> SQL Server (horizontal)
draw_arrow(ax, 11.2 - 0.02, row3_y + 0.35, 3.7 + 3.2 + 0.02, row3_y + 0.35,
           PINK, ls=(0, (5, 3)), lw=1.0, style="-")

# ── legend strip ─────────────────────────────────────────────────────────────
legend_y = 0.75
legend_items = [
    ("ReAct Agent", CYAN),
    ("Self-Critique", ORANGE),
    ("Tools", GREEN),
    ("Finalize", PURPLE),
    ("LLMs", PINK),
    ("Semantic Layer", BLUE),
    ("SQL Server", YELLOW),
    ("MCP Server", PINK),
    ("Excel Export", TEXT_DIM),
]

lx = 1.8
for label, color in legend_items:
    draw_dot(ax, lx, legend_y, 0.075, color, zorder=6)
    ax.text(lx + 0.18, legend_y, label, ha="left", va="center", fontsize=7.5,
            color=color, fontweight="bold", zorder=6)
    lx += 0.18 + len(label) * 0.115 + 0.55

# ── footer ───────────────────────────────────────────────────────────────────
ax.text(9.75, -0.7,
        "LangGraph  ·  FastAPI  ·  React + Vite  ·  SQL Server  ·  OpenRouter  ·  MCP Protocol  ·  Excel / PNG Export",
        ha="center", va="center", fontsize=8, color=TEXT_FAINT, zorder=5, style="italic")

# thin separator line above footer
from matplotlib.patches import FancyBboxPatch as FBP
sep = FBP((3.5, -0.45), 12.5, 0.015, boxstyle="round,pad=0.005",
          facecolor="#1c2848", edgecolor="none", alpha=0.5, zorder=4)
ax.add_patch(sep)

# ── save ─────────────────────────────────────────────────────────────────────
fig.savefig(OUT, facecolor=BG, bbox_inches="tight", pad_inches=0.3)
plt.close(fig)
print(f"Saved -> {OUT}")
