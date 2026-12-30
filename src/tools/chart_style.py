"""Chart colours shared by the PNG charts and the frontend (see frontend/app/components/interactive-chart.tsx).

Operator comparisons always use MTN Irancell = yellow and MCI = blue.
"""

from __future__ import annotations

import re

MTN_COLOR = "#F2C200"  # MTN Irancell yellow
MCI_COLOR = "#1F5AA6"  # MCI (Hamrah-e Aval) blue
PALETTE = ("#1e559a", "#d4a255", "#438b8f", "#815d91", "#c4553d", "#5b8c3a", "#7a7f87", "#b0447e")

_MTN = re.compile(r"(^|[^a-z])(mtn|irancell)|ایرانسل|ایران سل", re.IGNORECASE)
_MCI = re.compile(r"(^|[^a-z])(mci|hamrah)|همراه", re.IGNORECASE)


def operator_color(name: str) -> str | None:
    """Yellow for an MTN Irancell series, blue for an MCI series, None otherwise."""
    text = str(name or "")
    if _MTN.search(text):
        return MTN_COLOR
    if _MCI.search(text):
        return MCI_COLOR
    return None


def series_colors(names: list[str]) -> dict[str, str]:
    """Operator colours where they apply, the palette (skipping used colours) for the rest."""
    colors = {n: c for n in names if (c := operator_color(n))}
    free = iter(c for c in PALETTE if c not in colors.values())
    for name in names:
        if name not in colors:
            colors[name] = next(free, PALETTE[0])
    return colors
