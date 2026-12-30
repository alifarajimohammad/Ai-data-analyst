"""Chart builder using matplotlib, seaborn, and plotly."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib
import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px
import plotly.io as pio
import seaborn as sns
from loguru import logger

matplotlib.use("Agg")

_FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
_FONT_READY = False


def _setup_persian_font() -> None:
    """Register the Vazirmatn font so Persian text renders in charts."""
    global _FONT_READY
    if _FONT_READY:
        return
    font_file = _FONT_DIR / "Vazirmatn-Regular.ttf"
    if font_file.exists():
        from matplotlib import font_manager

        font_manager.fontManager.addfont(str(font_file))
        bold = _FONT_DIR / "Vazirmatn-Bold.ttf"
        if bold.exists():
            font_manager.fontManager.addfont(str(bold))
        plt.rcParams["font.family"] = ["Vazirmatn", "DejaVu Sans"]
        logger.info("Vazirmatn font registered for charts")
    else:
        logger.warning("Vazirmatn font not found at {}", font_file)
    _FONT_READY = True


def _shape(text: str) -> str:
    """Reshape Persian text for correct visual order in matplotlib."""
    if not text:
        return text
    try:
        from bidi.algorithm import get_display

        import arabic_reshaper

        if any("؀" <= ch <= "ۿ" for ch in text):
            # Isolates keep technical LTR tokens and parentheses stable inside RTL titles.
            protected = re.sub(
                r"([A-Za-z0-9][A-Za-z0-9+._/%-]*(?:\s+[A-Za-z0-9+._/%-]+)*|\([^()]*[A-Za-z0-9%][^()]*\))",
                "\u2066\\1\u2069",
                text,
            )
            return get_display(arabic_reshaper.reshape(protected))
    except Exception:
        pass
    return text


@dataclass
class ChartArtifact:
    """Represents a generated chart file."""

    path: str
    chart_type: str
    title: str
    description: str


class ChartBuilder:
    """Generate charts from DataFrames and save to disk."""

    def __init__(self, output_dir: str = "output") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        sns.set_theme(style="whitegrid", palette="husl")
        _setup_persian_font()

    def _save_path(self, name: str, ext: str = "png") -> str:
        path = self.output_dir / f"{name}.{ext}"
        return str(path)

    @staticmethod
    def _title(text: str) -> str:
        return _shape(text)

    def bar_chart(
        self,
        df: pd.DataFrame,
        x: str,
        y: str,
        title: str = "Bar Chart",
        name: str = "bar_chart",
    ) -> ChartArtifact:
        """Create a bar chart."""
        fig, ax = plt.subplots(figsize=(10, 6))
        sns.barplot(data=df, x=x, y=y, ax=ax)
        ax.set_title(self._title(title))
        ax.set_xlabel(x)
        ax.set_ylabel(y)
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=150)
        plt.close(fig)
        logger.info("Saved bar chart to {}", path)
        return ChartArtifact(path=path, chart_type="bar", title=title, description=f"Bar chart of {y} by {x}")

    def series_chart(
        self,
        df: pd.DataFrame,
        x: str,
        ys: list[str],
        kind: str,
        colors: dict[str, str],
        labels: dict[str, str],
        title: str,
        name: str,
        ylabel: str = "",
    ) -> ChartArtifact:
        """Grouped bars (kind='bar') or lines (kind='line') of several series with fixed colours."""
        fig, ax = plt.subplots(figsize=(11, 6.2))
        positions = list(range(len(df)))
        if kind == "line":
            for y in ys:
                ax.plot(positions, df[y], color=colors.get(y), linewidth=2.4,
                        marker="o" if len(df) <= 40 else None, markersize=4, label=_shape(labels.get(y, y)))
        else:
            width = 0.8 / max(len(ys), 1)
            for i, y in enumerate(ys):
                offset = (i - (len(ys) - 1) / 2) * width
                ax.bar([p + offset for p in positions], df[y], width=width * 0.95, color=colors.get(y),
                       label=_shape(labels.get(y, y)))
        step = max(1, len(df) // 16) if kind == "line" else 1
        ax.set_xticks(positions[::step], [_shape(str(v)) for v in df[x]][::step], rotation=45, ha="right")
        ax.set_title(self._title(title), pad=14)
        if ylabel:
            ax.set_ylabel(_shape(ylabel))
        ax.grid(axis="y", alpha=0.25)
        ax.grid(axis="x", visible=False)
        if len(ys) > 1:
            ax.legend(loc="best", frameon=False)
        fig.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        logger.info("Saved {} chart ({} series) to {}", kind, len(ys), path)
        return ChartArtifact(path=path, chart_type=kind, title=title,
                             description=", ".join(labels.get(y, y) for y in ys) + f" by {x}")

    def multi_line_chart(
        self,
        df: pd.DataFrame,
        x: str,
        y: str,
        hue: str,
        title: str = "Line Chart",
        name: str = "multi_line_chart",
        ylabel: str | None = None,
    ) -> ChartArtifact:
        """One line per category (province / sector / vendor / KPI)."""
        fig, ax = plt.subplots(figsize=(10, 6))
        data = df.copy()
        if hue in data.columns:
            data[hue] = data[hue].map(lambda value: _shape(str(value)))
        sns.lineplot(data=data, x=x, y=y, hue=hue, marker="o", ax=ax)
        ax.set_title(self._title(title))
        ax.set_xlabel(self._title(x))
        if ylabel:
            ax.set_ylabel(self._title(ylabel))
        ax.legend(loc="best", fontsize=8)
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=150)
        plt.close(fig)
        logger.info("Saved multi-line chart to {}", path)
        return ChartArtifact(
            path=path, chart_type="line", title=title,
            description=f"{y} over {x} by {hue}",
        )

    def dual_axis_chart(
        self,
        df: pd.DataFrame,
        x: str,
        bar: str,
        line: str,
        title: str,
        name: str,
        left_ylabel: str,
        right_ylabel: str,
        bar_label: str,
        line_label: str,
    ) -> ChartArtifact:
        """Payload bars on the left axis and throughput line on the right axis."""
        fig, left = plt.subplots(figsize=(11, 6.5))
        right = left.twinx()
        positions = range(len(df))
        left.bar(positions, df[bar], width=0.62, color="#2457a7", alpha=0.82, label=_shape(bar_label))
        right.plot(positions, df[line], color="#d09a3d", linewidth=2.6, marker="o", label=_shape(line_label))
        left.set_xticks(list(positions), df[x].astype(str), rotation=45, ha="right")
        left.set_ylabel(_shape(left_ylabel), color="#2457a7")
        right.set_ylabel(_shape(right_ylabel), color="#9b6a19")
        left.tick_params(axis="y", colors="#2457a7")
        right.tick_params(axis="y", colors="#9b6a19")
        left.set_xlabel(_shape(x))
        left.set_title(self._title(title), pad=16)
        left.grid(axis="y", alpha=0.22)
        right.grid(False)
        handles = left.get_legend_handles_labels()[0] + right.get_legend_handles_labels()[0]
        labels = left.get_legend_handles_labels()[1] + right.get_legend_handles_labels()[1]
        left.legend(handles, labels, loc="upper left", frameon=False)
        fig.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=170, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        logger.info("Saved dual-axis chart to {}", path)
        return ChartArtifact(
            path=path,
            chart_type="dual_axis",
            title=title,
            description=f"{bar_label} as bars and {line_label} on the secondary axis",
        )

    def line_chart(
        self,
        df: pd.DataFrame,
        x: str,
        y: str,
        title: str = "Line Chart",
        name: str = "line_chart",
        ylabel: str | None = None,
    ) -> ChartArtifact:
        """Create a line chart."""
        fig, ax = plt.subplots(figsize=(10, 6))
        sns.lineplot(data=df, x=x, y=y, ax=ax, marker="o")
        ax.set_title(self._title(title))
        ax.set_xlabel(self._title(x))
        if ylabel:
            ax.set_ylabel(self._title(ylabel))
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=150)
        plt.close(fig)
        logger.info("Saved line chart to {}", path)
        return ChartArtifact(path=path, chart_type="line", title=title, description=f"Line chart of {y} over {x}")

    def pie_chart(
        self,
        df: pd.DataFrame,
        labels: str,
        values: str,
        title: str = "Pie Chart",
        name: str = "pie_chart",
    ) -> ChartArtifact:
        """Create a pie chart."""
        fig, ax = plt.subplots(figsize=(8, 8))
        ax.pie(df[values], labels=df[labels], autopct="%1.1f%%", startangle=90)
        ax.set_title(self._title(title))
        plt.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=150)
        plt.close(fig)
        logger.info("Saved pie chart to {}", path)
        return ChartArtifact(path=path, chart_type="pie", title=title, description=f"Pie chart of {values} by {labels}")

    def scatter_plot(
        self,
        df: pd.DataFrame,
        x: str,
        y: str,
        title: str = "Scatter Plot",
        name: str = "scatter_plot",
        hue: str | None = None,
    ) -> ChartArtifact:
        """Create a scatter plot."""
        fig, ax = plt.subplots(figsize=(10, 6))
        sns.scatterplot(data=df, x=x, y=y, hue=hue, ax=ax, alpha=0.7)
        ax.set_title(self._title(title))
        plt.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=150)
        plt.close(fig)
        logger.info("Saved scatter plot to {}", path)
        return ChartArtifact(path=path, chart_type="scatter", title=title, description=f"Scatter plot of {y} vs {x}")

    def histogram(
        self,
        df: pd.DataFrame,
        column: str,
        title: str = "Histogram",
        name: str = "histogram",
        bins: int = 30,
    ) -> ChartArtifact:
        """Create a histogram."""
        fig, ax = plt.subplots(figsize=(10, 6))
        sns.histplot(data=df, x=column, bins=bins, ax=ax, kde=True)
        ax.set_title(self._title(title))
        plt.tight_layout()
        path = self._save_path(name)
        fig.savefig(path, dpi=150)
        plt.close(fig)
        logger.info("Saved histogram to {}", path)
        return ChartArtifact(path=path, chart_type="histogram", title=title, description=f"Histogram of {column}")

    def plotly_interactive(
        self,
        df: pd.DataFrame,
        chart_type: str,
        x: str,
        y: str,
        title: str = "Interactive Chart",
        name: str = "interactive_chart",
        **kwargs: Any,
    ) -> ChartArtifact:
        """Create an interactive Plotly chart and save as HTML."""
        chart_funcs = {
            "bar": px.bar,
            "line": px.line,
            "scatter": px.scatter,
            "histogram": px.histogram,
        }
        func = chart_funcs.get(chart_type, px.bar)
        fig = func(df, x=x, y=y, title=title, **kwargs)
        path = self._save_path(name, ext="html")
        pio.write_html(fig, path)
        logger.info("Saved interactive chart to {}", path)
        return ChartArtifact(path=path, chart_type=f"plotly_{chart_type}", title=title, description=f"Interactive {chart_type} chart")
