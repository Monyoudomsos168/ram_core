"""Number and duration formatting shared across the UI."""

from __future__ import annotations

import math

GB = 1024 ** 3
MB = 1024 ** 2


def compact(value: float) -> str:
    """A readable figure for a stat tile or axis tick.

    Keeps roughly three significant digits and adds thousands separators, so
    values stay comparable at a glance without a wall of decimals.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    magnitude = abs(value)
    if magnitude >= 100_000:
        return f"{value / 1000:,.0f}K"
    if magnitude >= 1000:
        return f"{value:,.0f}"
    if magnitude >= 100:
        return f"{value:.0f}"
    if magnitude >= 10:
        return f"{value:.1f}"
    if magnitude >= 1:
        return f"{value:.2f}"
    if magnitude == 0:
        return "0"
    return f"{value:.3f}"


def axis_tick(value: float) -> str:
    """Short tick label — axis ticks get a coarser treatment than tile values."""
    magnitude = abs(value)
    if magnitude >= 1_000_000:
        return f"{value / 1_000_000:g}M"
    if magnitude >= 1000:
        return f"{value / 1000:g}K"
    if magnitude >= 10 or value == int(value):
        return f"{value:g}"
    return f"{value:.1f}"


def gigabytes(num_bytes: float) -> str:
    return f"{num_bytes / GB:.1f} GB"


def duration(seconds: float) -> str:
    """H:MM:SS, dropping the hour when it is zero."""
    if seconds is None or seconds < 0:
        return "—"
    seconds = int(seconds)
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def nice_ceiling(value: float) -> float:
    """Round up to a clean axis maximum (1, 2, 2.5, 5, 10 × a power of ten)."""
    if value <= 0:
        return 1.0
    exponent = math.floor(math.log10(value))
    base = 10.0 ** exponent
    for step in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0):
        if value <= step * base * 1.0001:
            return step * base
    return 10.0 * base
