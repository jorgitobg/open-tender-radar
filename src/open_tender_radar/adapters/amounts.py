"""Shared parsing of estimated amounts published by the sources."""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any


def _usable(value: float) -> bool:
    return math.isfinite(value) and value >= 0


def total_amount(raw: Iterable[Any]) -> float | None:
    """Sum of the published amounts, or ``None`` when there is no usable total.

    NaN, infinite, negative, boolean or out-of-range entries make the whole total
    unpublished: a partial sum could pass the profile limits by mistake. Non-numeric
    text still raises ``ValueError`` so the adapter reports the entry as an issue.
    """
    items = list(raw)
    try:
        # Convert every item first so non-numeric ones are reported whatever their position.
        values = [float(item) for item in items]
    except OverflowError:
        return None
    if not values or any(isinstance(item, bool) for item in items):
        return None
    if not all(_usable(v) for v in values):
        return None
    total = sum(values)
    return total if _usable(total) else None
