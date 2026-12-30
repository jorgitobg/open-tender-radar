"""Pure parser for TED Search API v3 responses (no network)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any, cast

from open_tender_radar.adapters.amounts import total_amount
from open_tender_radar.adapters.links import ted_url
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


def _value(notice: dict[str, Any]) -> tuple[float | None, str | None]:
    """The procedure-level total when TED publishes one, otherwise the sum of the lots.

    The two are never added. Lot fields are validated either way. An unusable procedure
    total stays unpublished instead of falling back to the lots. A zero procedure total
    is a placeholder TED uses for "no figure": the lots count only if their sum is positive.
    """
    lot_total = total_amount(_list(notice, "estimated-value-lot"))
    lot_currency = _currency(notice)
    total = cast("Any", notice.get("estimated-value-proc"))
    if total is None:
        return lot_total, lot_currency
    if not isinstance(total, str | int | float):
        raise ValueError("estimated-value-proc must be a number or numeric string")
    raw = cast("Any", notice.get("estimated-value-cur-proc"))
    if raw is not None and not isinstance(raw, str):
        raise ValueError("estimated-value-cur-proc must be a string")
    try:
        amount = total_amount([total])
    except ValueError:
        raise ValueError("estimated-value-proc is not a number") from None
    if amount == 0:
        return lot_total or None, lot_currency
    currency = raw.strip().upper() if raw else ""
    if currency and lot_currency and currency != lot_currency:
        # Conflicting declarations are kept visible so the value is never compared.
        currency = "+".join(sorted({currency, *lot_currency.split("+")}))
    return amount, currency or lot_currency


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
    estimated_value, currency = _value(notice)
    return Tender(
        id=str(pub),
        source=Source.TED,
        title=title,
        buyer=_buyer(notice),
        cpv=frozenset(cast("list[str]", cpv)),
        estimated_value=estimated_value,
        currency=currency,
        deadline=min(deadlines) if deadlines else None,
        notice_type=notice_type or None,
        url=ted_url(str(pub)),
    )


def parse_ted(payload: bytes | str) -> ParseResult:
    """Parse a TED search response; malformed notices become issues, never exceptions."""
    try:
        data = json.loads(payload)
        notices = data["notices"]
        if not isinstance(notices, list):
            raise TypeError("notices must be a list")
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        return ParseResult((), (ParseIssue(Source.TED, "<response>", f"unreadable: {exc}"),))
    tenders: list[Tender] = []
    issues: list[ParseIssue] = []
    for i, notice in enumerate(cast("list[Any]", notices)):
        try:
            tenders.append(_parse_one(notice))
        except (KeyError, ValueError, TypeError, AttributeError, RecursionError) as exc:
            number = (
                cast("dict[str, Any]", notice).get("publication-number")
                if isinstance(notice, dict)
                else None
            )
            # Never str() a container here: a deeply nested one would raise again.
            ref = str(number) if isinstance(number, str | int) else f"#{i}"
            issues.append(ParseIssue(Source.TED, ref, str(exc)))
    return ParseResult(tuple(tenders), tuple(issues))
