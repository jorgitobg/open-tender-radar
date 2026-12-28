"""Pure parser for TED Search API v3 responses (no network)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any, cast

from open_tender_radar.adapters.amounts import total_amount
from open_tender_radar.domain.models import ParseIssue, ParseResult, Source, Tender


def _date(raw: str) -> date:
    return date.fromisoformat(raw[:10])


def _title(notice: dict[str, Any]) -> str:
    titles = cast("dict[str, Any]", notice.get("notice-title") or {})
    for lang in ("spa", "eng"):
        if titles.get(lang):
            return str(titles[lang])
    return next((str(v) for v in titles.values() if v), "")


def _buyer(notice: dict[str, Any]) -> str:
    names = cast("dict[str, list[Any]]", notice.get("buyer-name") or {})
    for lang in ("spa", "eng", *names):
        vals = names.get(lang)
        if vals:
            return str(vals[0])
    return ""


def _currency(notice: dict[str, Any]) -> str | None:
    """Distinct lot currencies, upper-cased and joined, so a mix can never pass as EUR.

    A blank entry next to declared ones is kept as ``UNDECLARED`` (one lot's currency is
    unknown, so the summed value cannot be compared). All blank or no field: ``None``.
    """
    raw = cast("Any", notice.get("estimated-value-cur-lot"))
    if raw is None:
        return None
    if not isinstance(raw, list) or not all(isinstance(c, str) for c in cast("list[Any]", raw)):
        raise ValueError("estimated-value-cur-lot must be a list of strings")
    entries = [c.strip().upper() for c in cast("list[str]", raw)]
    codes = {c for c in entries if c}
    if codes and "" in entries:
        codes.add("UNDECLARED")
    return "+".join(sorted(codes)) or None


def _list(notice: dict[str, Any], field: str) -> list[Any]:
    """A field TED publishes as an array; absent or null is empty, any other type is an error."""
    raw = cast("Any", notice.get(field))
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{field} must be a list")
    return cast("list[Any]", raw)


def _parse_one(notice: dict[str, Any]) -> Tender:
    pub = notice["publication-number"]
    deadlines = [_date(d) for d in _list(notice, "deadline-receipt-tender-date-lot")]
    notice_type = notice.get("notice-type")
    if notice_type is not None and not isinstance(notice_type, str):
        raise ValueError("notice-type must be a string")
    cpv = _list(notice, "classification-cpv")
    if not all(isinstance(c, str) for c in cpv):
        raise ValueError("classification-cpv must be a list of strings")
    title = _title(notice)
    if not title:
        raise ValueError("missing title")
    return Tender(
        id=str(pub),
        source=Source.TED,
        title=title,
        buyer=_buyer(notice),
        cpv=frozenset(cast("list[str]", cpv)),
        estimated_value=total_amount(_list(notice, "estimated-value-lot")),
        currency=_currency(notice),
        deadline=min(deadlines) if deadlines else None,
        notice_type=notice_type or None,
    )


def parse_ted(payload: bytes | str) -> ParseResult:
    """Parse a TED search response; malformed notices become issues, never exceptions."""
    try:
        data = json.loads(payload)
        notices = data["notices"]
        if not isinstance(notices, list):
            raise TypeError("notices must be a list")
    except (ValueError, KeyError, TypeError) as exc:
        return ParseResult((), (ParseIssue(Source.TED, "<response>", f"unreadable: {exc}"),))
    tenders: list[Tender] = []
    issues: list[ParseIssue] = []
    for i, notice in enumerate(cast("list[Any]", notices)):
        try:
            tenders.append(_parse_one(notice))
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            ref = (
                str(cast("dict[str, Any]", notice).get("publication-number", f"#{i}"))
                if isinstance(notice, dict)
                else f"#{i}"
            )
            issues.append(ParseIssue(Source.TED, ref, str(exc)))
    return ParseResult(tuple(tenders), tuple(issues))
