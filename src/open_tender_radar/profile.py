"""Load a synthetic capability profile from YAML."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, cast

import yaml

from .domain.models import Profile


def _strs(raw: Any) -> tuple[str, ...]:
    return tuple(str(x) for x in cast("list[Any]", raw or []))


def _number(data: dict[str, Any], key: str) -> float:
    """A finite, non-negative number; numeric strings pass (PyYAML reads `1e6` as one)."""
    raw: Any = data[key]
    error = ValueError(f"profile {key} must be a finite non-negative number, got {raw!r:.40}")
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise error
    try:
        number = float(raw)
    except (ValueError, OverflowError):
        raise error from None
    if not math.isfinite(number) or number < 0:
        raise error
    return number


def load_profile(path: Path) -> Profile:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("profile must be a YAML mapping")
    d = cast("dict[str, Any]", data)
    if not d.get("cpv_prefixes"):
        raise ValueError("profile needs at least one cpv_prefixes entry")
    min_value = _number(d, "min_value") if d.get("min_value") is not None else None
    max_value = _number(d, "max_value") if d.get("max_value") is not None else None
    if min_value is not None and max_value is not None and min_value > max_value:
        raise ValueError("profile min_value must not be greater than max_value")
    days = _number(d, "min_days_to_deadline") if "min_days_to_deadline" in d else 7.0
    if not days.is_integer():
        raise ValueError(f"profile min_days_to_deadline must be a whole number, got {days}")
    return Profile(
        name=str(d.get("name", "unnamed")),
        cpv_prefixes=_strs(d["cpv_prefixes"]),
        include_keywords=_strs(d.get("include_keywords")),
        exclude_keywords=_strs(d.get("exclude_keywords")),
        min_value=min_value,
        max_value=max_value,
        min_days_to_deadline=int(days),
    )
