"""CLI: triage tenders from recorded fixtures or local files, fully offline."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import NoReturn

import yaml

from .adapters.placsp import parse_placsp
from .adapters.ted import parse_ted
from .domain.evaluation import evaluate
from .domain.filtering import filter_tenders
from .domain.models import Evaluation, ParseResult, Profile, Verdict
from .profile import load_profile
from .report import render_json, render_markdown
from .sanitize import clean

_ORDER = {Verdict.GO: 0, Verdict.REVIEW: 1, Verdict.NO_GO: 2}


def triage(results: Sequence[ParseResult], profile: Profile, today: date) -> list[Evaluation]:
    tenders = tuple(t for r in results for t in r.tenders)
    kept = [m.tender for m in filter_tenders(tenders, profile)]
    evals = [evaluate(t, profile, today) for t in kept]
    return sorted(evals, key=lambda e: (_ORDER[e.verdict], e.tender.id))


def render(evals: Sequence[Evaluation], issues: int, total: int) -> str:
    lines = [f"{total} tenders parsed, {len(evals)} match the profile, {issues} skipped", ""]
    for e in evals:
        t = e.tender
        ident, buyer, title = clean(t.id), clean(t.buyer), clean(t.title)
        lines.append(f"[{e.verdict}] {t.source}:{ident} | {buyer[:50]} | {title[:80]}")
        if t.url:
            lines.append(f"    notice  {t.url}")
        lines.extend(
            f"    {c.outcome.value:<7} {c.name:<9} {clean(c.evidence)}" for c in e.criteria
        )
    return "\n".join(lines)


def _encodable(text: str, encoding: str) -> str:
    """Spell what the stream cannot encode as ``\\uXXXX``, which also stays valid JSON."""
    try:
        text.encode(encoding)
        return text
    except UnicodeEncodeError:
        return "".join(c if c.encode(encoding, "ignore") else json.dumps(c)[1:-1] for c in text)


def _reject(p: argparse.ArgumentParser, flag: str, path: Path, reason: object) -> NoReturn:
    """Exit 2 with one printable line naming the file."""
    detail = (reason.strerror if isinstance(reason, OSError) else None) or str(reason)
    p.error(clean(" ".join(f"{flag} {path}: {detail}".split())))


def _parse(
    p: argparse.ArgumentParser, flag: str, path: Path, parser: Callable[[bytes], ParseResult]
) -> ParseResult:
    """Parse one input file; bad records stay issues, an unreadable file is an error."""
    try:
        result = parser(path.read_bytes())
    except (OSError, ValueError, LookupError) as exc:
        _reject(p, flag, path, exc)
    for issue in result.issues:
        if issue.ref in ("<response>", "<feed>") and issue.reason.startswith("unreadable: "):
            _reject(p, flag, path, issue.reason)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="open-tender-radar")
    p.add_argument("--profile", type=Path, required=True)
    p.add_argument("--ted", type=Path, action="append", default=[], help="TED JSON file")
    p.add_argument("--placsp", type=Path, action="append", default=[], help="PLACSP ATOM file")
    p.add_argument("--today", type=date.fromisoformat, default=date.today())
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--out", type=Path, help="write the report to this file instead of stdout")
    a = p.parse_args(argv)
    results = [_parse(p, "--ted", f, parse_ted) for f in a.ted]
    results += [_parse(p, "--placsp", f, parse_placsp) for f in a.placsp]
    try:
        profile = load_profile(a.profile)
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,  # PyYAML raises these three on bad explicit tags
        AttributeError,
        ArithmeticError,
        RecursionError,
        yaml.YAMLError,
    ) as exc:
        _reject(p, "--profile", a.profile, exc)
    evals = triage(results, profile, a.today)
    issues = sum(len(r.issues) for r in results)
    total = sum(len(r.tenders) for r in results)
    if a.format == "markdown":
        text = render_markdown(evals, total, issues)
    elif a.format == "json":
        text = render_json(evals, total, issues) + "\n"
    else:
        text = render(evals, issues=issues, total=total) + "\n"
    if a.out is not None:
        a.out.write_text(text, encoding="utf-8")
    else:
        print(_encodable(text, sys.stdout.encoding or "utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
