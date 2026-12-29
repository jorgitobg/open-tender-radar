"""TED live fetch, exercised only through fake transports (no network)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from open_tender_radar.adapters.ted_fetch import FetchError, TedSource
from open_tender_radar.domain.ports import TenderSource


def notice(number: int) -> dict[str, Any]:
    return {
        "publication-number": f"{number}-2026",
        "notice-title": {"spa": f"Servicio {number}"},
        "classification-cpv": ["72000000"],
        "links": {"xml": "not requested"},
    }


class FakeTransport:
    def __init__(self, *pages: bytes | list[dict[str, Any]], total: int = 1000) -> None:
        self.pages = [
            p if isinstance(p, bytes) else json.dumps({"notices": p, "totalNoticeCount": total})
            for p in pages
        ]
        self.requests: list[tuple[str, dict[str, Any]]] = []

    def post(self, url: str, body: bytes) -> bytes:
        self.requests.append((url, json.loads(body)))
        page = self.pages[len(self.requests) - 1]
        return page if isinstance(page, bytes) else page.encode()


def source(transport: FakeTransport, **kwargs: Any) -> TedSource:
    args: dict[str, Any] = {"country": "ESP", "cpv": "72000000", "since": date(2026, 12, 1)}
    return TedSource(transport=transport, page_size=2, **(args | kwargs))


def test_two_pages_are_merged_and_parse() -> None:
    fake = FakeTransport([notice(1), notice(2)], [notice(3)], total=3)
    port: TenderSource = source(fake)
    result = port.fetch()
    assert [t.id for t in result.tenders] == ["1-2026", "2-2026", "3-2026"]
    assert not result.issues
    assert [body["page"] for _, body in fake.requests] == [1, 2]


def test_request_asks_for_every_parser_field() -> None:
    fake = FakeTransport([], total=0)
    source(fake).search()
    url, body = fake.requests[0]
    assert url == "https://api.ted.europa.eu/v3/notices/search"
    assert body["query"] == (
        "buyer-country=ESP AND classification-cpv=72000000 AND publication-date>=20261201"
    )
    assert body["limit"] == 2
    assert set(body["fields"]) >= {
        "publication-number",
        "notice-title",
        "buyer-name",
        "classification-cpv",
        "notice-type",
        "deadline-receipt-tender-date-lot",
        "estimated-value-lot",
        "estimated-value-cur-lot",
        "estimated-value-proc",
        "estimated-value-cur-proc",
    }


def test_only_requested_fields_are_kept() -> None:
    payload = source(FakeTransport([notice(1)], total=1)).search().payload
    assert "links" not in json.loads(payload)["notices"][0]


def test_page_cap_is_honoured_and_reported() -> None:
    fake = FakeTransport(*([notice(i), notice(i + 1)] for i in (1, 3, 5)))
    found = source(fake, max_pages=2).search()
    assert len(fake.requests) == 2
    assert found.truncated
    assert len(json.loads(found.payload)["notices"]) == 4


def test_complete_result_on_the_last_allowed_page_is_not_truncated() -> None:
    fake = FakeTransport([notice(1), notice(2)], total=2)
    assert not source(fake, max_pages=1).search().truncated


@pytest.mark.parametrize(
    "page",
    [
        b"<html>oops</html>",
        b"[]",
        b'{"notices": {}}',
        b'{"notices": [], "timedOut": true}',
    ],
)
def test_unusable_response_is_an_error(page: bytes) -> None:
    with pytest.raises(FetchError):
        source(FakeTransport(page)).search()


@pytest.mark.parametrize(
    "bad",
    [
        {"country": "ESP OR buyer-country=FRA"},
        {"country": "esp"},
        {"country": "ESP\n"},
        {"cpv": "72000000)"},
        {"cpv": "7200000"},
        {"cpv": "\u0667\u0662000000"},
        {"max_pages": 0},
        {"max_pages": 61},
    ],
)
def test_inputs_that_could_alter_the_query_are_rejected(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        source(FakeTransport(), **bad)
