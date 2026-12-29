"""Stdlib transport for the TED search: https to one host, bounded in time and size."""

from __future__ import annotations

import http.client
import queue
import threading
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from open_tender_radar.adapters.ted_fetch import FetchError

HOST = "api.ted.europa.eu"
TIMEOUT_SECONDS = 30.0
MAX_BYTES = 20 * 1024 * 1024  # per page


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: Any, msg: Any, headers: Any, newurl: Any
    ) -> None:
        return None  # urllib then raises HTTPError with the 3xx status


class UrllibTransport:
    def __init__(
        self,
        *handlers: urllib.request.BaseHandler,
        timeout: float = TIMEOUT_SECONDS,
        max_bytes: int = MAX_BYTES,
    ) -> None:
        self._opener = urllib.request.build_opener(_NoRedirect, *handlers)
        self._timeout = timeout
        self._max_bytes = max_bytes

    def post(self, url: str, body: bytes) -> bytes:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != HOST:
            raise FetchError(f"refusing to request anything but https://{HOST}")
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        # A socket timeout only bounds one read, so a trickle (headers, chunk framing, error
        # body) could last for ever. The caller waits on a worker for the whole request instead.
        abandoned = threading.Event()
        outcome: queue.Queue[bytes | BaseException] = queue.Queue()

        def work() -> None:
            try:
                outcome.put(self._exchange(request, abandoned))
            except BaseException as exc:  # noqa: BLE001 - re-raised by the caller
                outcome.put(exc)

        threading.Thread(target=work, daemon=True).start()
        try:
            result = outcome.get(timeout=self._timeout)
        except queue.Empty:
            raise FetchError("TED request timed out") from None
        finally:
            abandoned.set()
        if isinstance(result, BaseException):
            raise result
        return result

    def _exchange(self, request: urllib.request.Request, abandoned: threading.Event) -> bytes:
        received = bytearray()
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                while not abandoned.is_set() and (chunk := response.read1(65536)):
                    received += chunk
                    if len(received) > self._max_bytes:
                        raise FetchError(f"TED response larger than {self._max_bytes} bytes")
        except urllib.error.HTTPError as exc:
            raise FetchError(f"TED answered HTTP {exc.code}{_detail(exc)}") from None
        except (OSError, http.client.HTTPException, ValueError) as exc:
            # ValueError: urllib raises it for a malformed redirect Location.
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            raise FetchError(f"could not reach TED: {reason}") from None
        return bytes(received)


def _detail(error: urllib.error.HTTPError) -> str:
    """The start of the error body, reduced to one printable line."""
    try:
        text = error.read(300).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        return ""
    line = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return f": {line}" if line else ""
