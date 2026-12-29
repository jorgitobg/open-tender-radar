"""The stdlib transport, driven through real urllib machinery with a fake HTTPS handler."""

from __future__ import annotations

import io
import urllib.request
from email.message import Message
from typing import Any
from urllib.response import addinfourl

import pytest

from open_tender_radar.adapters.ted_fetch import SEARCH_URL, FetchError
from open_tender_radar.adapters.ted_http import UrllibTransport


class FakeHTTPS(urllib.request.HTTPSHandler):
    def __init__(
        self,
        status: int = 200,
        body: bytes = b"{}",
        location: str = "",
        error: Exception | None = None,
    ) -> None:
        super().__init__()
        self.status, self.body, self.location, self.error = status, body, location, error
        self.seen: list[tuple[str, str, Any]] = []

    def https_open(  # pyright: ignore[reportIncompatibleMethodOverride]
        self, req: urllib.request.Request
    ) -> addinfourl:
        self.seen.append((req.full_url, req.get_method(), req.timeout))
        if self.error:
            raise self.error
        headers = Message()
        if self.location:
            headers["Location"] = self.location
        response = addinfourl(io.BytesIO(self.body), headers, req.full_url, self.status)
        response.msg = "Fake"  # type: ignore[attr-defined]
        return response


def test_posts_with_a_timeout_and_returns_the_body() -> None:
    fake = FakeHTTPS(body=b'{"notices": []}')
    transport = UrllibTransport(fake, timeout=7)
    assert transport.post(SEARCH_URL, b"{}") == b'{"notices": []}'
    assert fake.seen == [(SEARCH_URL, "POST", 7)]


@pytest.mark.parametrize(
    "url", ["http://api.ted.europa.eu/v3", "https://example.org/v3", "file:///etc/hostname"]
)
def test_only_the_https_ted_host_is_requested(url: str) -> None:
    fake = FakeHTTPS()
    with pytest.raises(FetchError, match="refusing"):
        UrllibTransport(fake).post(url, b"{}")
    assert not fake.seen


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_redirects_are_not_followed(status: int) -> None:
    fake = FakeHTTPS(status, location="http://example.org/")
    with pytest.raises(FetchError, match=str(status)):
        UrllibTransport(fake).post(SEARCH_URL, b"{}")
    assert len(fake.seen) == 1


def test_http_error_message_carries_status_and_detail() -> None:
    fake = FakeHTTPS(400, b'{"message":\n"bad query \x1b[31m"}')
    with pytest.raises(FetchError, match=r"HTTP 400.*bad query") as caught:
        UrllibTransport(fake).post(SEARCH_URL, b"{}")
    assert str(caught.value).isprintable()


@pytest.mark.parametrize("error", [TimeoutError("timed out"), OSError("unreachable")])
def test_network_failures_become_fetch_errors(error: Exception) -> None:
    with pytest.raises(FetchError, match=str(error)):
        UrllibTransport(FakeHTTPS(error=error)).post(SEARCH_URL, b"{}")


def test_response_size_is_capped() -> None:
    assert UrllibTransport(FakeHTTPS(body=b"x" * 10), max_bytes=10).post(SEARCH_URL, b"")
    with pytest.raises(FetchError, match="larger than"):
        UrllibTransport(FakeHTTPS(body=b"x" * 11), max_bytes=10).post(SEARCH_URL, b"")


def test_a_slow_response_hits_the_total_deadline() -> None:
    ticks = iter([0.0, 100.0])
    transport = UrllibTransport(FakeHTTPS(body=b"x"), timeout=5, clock=lambda: next(ticks))
    with pytest.raises(FetchError, match="timed out"):
        transport.post(SEARCH_URL, b"")
