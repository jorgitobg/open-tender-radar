"""``fetch-ted`` command: the only part of the package that opens a network connection."""

from __future__ import annotations

import argparse
import os
import re
import stat
import sys
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from .adapters.ted import parse_ted
from .adapters.ted_fetch import (
    DEFAULT_PAGES,
    MAX_PAGES,
    FetchError,
    SearchResult,
    TedSource,
    Transport,
)
from .adapters.ted_http import UrllibTransport


def _since(text: str) -> date:
    if not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _write(out: Path, payload: bytes) -> None:
    """Replace ``out`` only once the new content is on disk; a failure leaves it as it was."""
    if out.exists() and not out.is_file():  # a pipe or device cannot be replaced
        out.write_bytes(payload)
        return
    target = out.resolve()
    if target.exists():
        mode = stat.S_IMODE(target.stat().st_mode)
    else:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    temp = Path(name)
    try:
        with open(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temp.chmod(mode)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None, transport: Transport | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="open-tender-radar fetch-ted",
        description="Download TED notices into a file that --ted can read.",
    )
    p.add_argument("--country", required=True, help="buyer country, ISO alpha-3 (ESP)")
    p.add_argument("--cpv", required=True, help="8-digit CPV code")
    p.add_argument("--since", type=_since, required=True, help="publication date, YYYY-MM-DD")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--max-pages",
        type=int,
        default=DEFAULT_PAGES,
        help=f"pages of 250 notices, 1 to {MAX_PAGES} (default {DEFAULT_PAGES})",
    )
    a = p.parse_args(argv)
    try:
        source = TedSource(
            transport or UrllibTransport(), a.country, a.cpv, a.since, max_pages=a.max_pages
        )
    except ValueError as exc:
        p.error(str(exc))
    try:
        found = source.search()
    except FetchError as exc:
        print(f"fetch-ted: {exc}", file=sys.stderr)
        return 1
    try:
        _write(a.out, found.payload)
    except OSError as exc:
        print(f"fetch-ted: cannot write {a.out}: {exc.strerror}", file=sys.stderr)
        return 1
    parsed = parse_ted(found.payload)
    print(
        f"wrote {len(parsed.tenders) + len(parsed.issues)} notices to {a.out}"
        f" ({len(parsed.issues)} unreadable)",
        file=sys.stderr,
    )
    if found.truncated:
        count = len(parsed.tenders) + len(parsed.issues)
        print(f"fetch-ted: {_incomplete(found, count, a.max_pages)}", file=sys.stderr)
    return 0


def _incomplete(found: SearchResult, count: int, max_pages: int) -> str:
    if not found.capped:
        return f"TED reported {found.total} notices but returned {count}; the file is incomplete"
    reached = f"page cap reached; the file holds {count} of {found.total or 'more'} notices"
    if max_pages < MAX_PAGES:
        return f"{reached}; raise --max-pages (at most {MAX_PAGES}) to fetch more"
    return (
        f"{reached}; this command cannot fetch the rest "
        "(a later --since narrows the search, it does not retrieve them)"
    )
