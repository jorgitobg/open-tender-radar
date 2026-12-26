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
    values: list[float] = []
    for item in raw:
        if isinstance(item, bool):
            return None
        try:
            value = float(item)
        except OverflowError:
            return None
        if not _usable(value):
            return None
        values.append(value)
    if not values:
        return None
    total = sum(values)
    return total if _usable(total) else None
