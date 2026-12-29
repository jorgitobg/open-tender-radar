"""Opt-in live search against the keyless TED Search API v3."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol, cast

from open_tender_radar.adapters.ted import parse_ted
from open_tender_radar.domain.models import ParseResult

SEARCH_URL = "https://api.ted.europa.eu/v3/notices/search"
PAGE_SIZE = 250  # the API maximum
MAX_PAGES = 60  # page-number pagination stops at 15,000 notices
DEFAULT_PAGES = 4
# Every field parse_ted reads, plus the publication date.
FIELDS = (
    "publication-number",
    "publication-date",
    "notice-title",
    "buyer-name",
    "classification-cpv",
    "notice-type",
    "deadline-receipt-tender-date-lot",
    "estimated-value-lot",
    "estimated-value-cur-lot",
    "estimated-value-proc",
    "estimated-value-cur-proc",
)


class FetchError(Exception):
    """The search could not be completed; the message is meant for the user."""


class Transport(Protocol):
    def post(self, url: str, body: bytes) -> bytes:
        """POST a JSON body and return the response body, or raise ``FetchError``."""
        ...


@dataclass(frozen=True, slots=True)
class SearchResult:
    payload: bytes  # {"notices": [...]}, readable by parse_ted
    truncated: bool  # more notices matched than the payload holds
    capped: bool = False  # ... because the page cap was reached
    total: int | None = None  # TED's totalNoticeCount, when it sent an integer


@dataclass(frozen=True)
class TedSource:
    """Notices of one buyer country and CPV code published on or after ``since``."""

    transport: Transport
    country: str
    cpv: str
    since: date
    max_pages: int = DEFAULT_PAGES
    page_size: int = PAGE_SIZE

    def __post_init__(self) -> None:
        # These values are spliced into TED's query language, so only exact shapes pass.
        if not re.fullmatch("[A-Z]{3}", self.country):
            raise ValueError("country must be three capital letters (ISO 3166-1 alpha-3)")
        if not re.fullmatch("[0-9]{8}", self.cpv):
            raise ValueError("cpv must be exactly 8 digits")
        if not 1 <= self.max_pages <= MAX_PAGES:
            raise ValueError(f"max pages must be between 1 and {MAX_PAGES}")

    def _page(self, number: int) -> tuple[list[Any], Any]:
        query = (
            f"buyer-country={self.country} AND classification-cpv={self.cpv}"
            f" AND publication-date>={self.since:%Y%m%d}"
        )
        body = {
            "query": query,
            "fields": list(FIELDS),
            "page": number,
            "limit": self.page_size,
            "scope": "ALL",
            "paginationMode": "PAGE_NUMBER",
        }
        raw = self.transport.post(SEARCH_URL, json.dumps(body).encode())
        try:
            data = cast("dict[str, Any]", json.loads(raw))
            notices = data["notices"]
            if not isinstance(notices, list):
                raise TypeError
        except (ValueError, KeyError, TypeError, RecursionError):
            raise FetchError("TED returned a response without a readable notices list") from None
        if data.get("timedOut"):
            raise FetchError("TED reported a search timeout, so the results are incomplete")
        return cast("list[Any]", notices), data.get("totalNoticeCount")

    def search(self) -> SearchResult:
        notices: list[Any] = []
        more = False
        total: int | None = None
        for number in range(1, self.max_pages + 1):
            page, reported = self._page(number)
            total = reported if isinstance(reported, int) else None
            notices.extend(
                {k: v for k, v in cast("dict[str, Any]", n).items() if k in FIELDS}
                if isinstance(n, dict)
                else n  # parse_ted reports it as an issue
                for n in page
            )
            more = len(page) >= self.page_size and (total is None or len(notices) < total)
            if not more:
                break
        payload = json.dumps({"notices": notices}, ensure_ascii=False, indent=1)
        # "replace": a lone surrogate escape in the response must not abort the write.
        short = total is not None and len(notices) < total
        return SearchResult(payload.encode("utf-8", "replace"), more or short, more, total)

    def fetch(self) -> ParseResult:
        return parse_ted(self.search().payload)
