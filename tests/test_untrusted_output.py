"""Tender text is untrusted: it must be inert in every output and never abort the report."""

from __future__ import annotations

import io
import json
import sys
import unicodedata
from pathlib import Path

import pytest

from open_tender_radar.adapters.ted import parse_ted
from open_tender_radar.cli import main
from open_tender_radar.sanitize import markdown

PROFILE = Path(__file__).parent.parent / "examples" / "profile.yaml"
NUMBER = "1-2026"


def _report(
    tmp_path: Path, fmt: str, title: str, buyer: str = "Comprador", number: str = NUMBER
) -> str:
    """Run the CLI on a synthetic TED response: one hostile notice and one ordinary one."""
    notices = [
        {
            "publication-number": n,
            "notice-title": {"spa": t},
            "buyer-name": {"spa": [b]},
            "classification-cpv": ["72000000"],
        }
        for n, t, b in ((number, title, buyer), ("2-2026", "Servicio normal", "Otro comprador"))
    ]
    source = tmp_path / "ted.json"
    source.write_text(json.dumps({"notices": notices}), encoding="utf-8")
    out = tmp_path / "report"
    args = ["--profile", str(PROFILE), "--ted", str(source), "--today", "2026-11-04"]
    assert main([*args, "--format", fmt, "--out", str(out)]) == 0
    return out.read_bytes().decode("utf-8")


def _controls(text: str) -> set[str]:
    return {c for c in text if c != "\n" and unicodedata.category(c) in {"Cc", "Cf", "Cs"}}


@pytest.mark.parametrize(
    ("hostile", "inert"),
    [
        ("[clic](javascript:alert(1))", r"\[clic\](javascript:alert(1))"),
        ("![x](https://evil.example.test/p.png)", r"!\[x\](https\://evil.example.test/p.png)"),
        ("<img src=x onerror=alert(1)>", r"\<img src=x onerror=alert(1)\>"),
        ("**negrita** _cursiva_ ~~tachado~~", r"\*\*negrita\*\* \_cursiva\_ \~\~tachado\~\~"),
        ("`codigo` $x$", r"\`codigo\` \$x\$"),
        ("&lt;script&gt; &#60; &#x3C;", r"\&lt;script\&gt; \&#60; \&#x3C;"),
        ("ver https://evil.example.test/a", r"ver https\://evil.example.test/a"),
        ("ver WWW.evil.example.test", r"ver WWW\.evil.example.test"),
        ("_www.evil.example.test", r"\_www\.evil.example.test"),
        ("escribe a x@evil.example.test", "escribe a x<!-- -->@evil.example.test"),
        ("mailto:x@evil.example.test", "mailto:x<!-- -->@evil.example.test"),
    ],
)
def test_hostile_title_and_buyer_are_inert_in_markdown(
    tmp_path: Path, hostile: str, inert: str
) -> None:
    md = _report(tmp_path, "markdown", hostile, buyer=hostile)
    assert f"TED:{NUMBER} - {inert}\n" in md
    assert f"Buyer: {inert}\n" in md
    assert hostile not in md


def test_spanish_text_is_not_over_escaped(tmp_path: Path) -> None:
    title = "Diseño (fase 1): I+D, S.A. & Cía. - año 2026/27, nº 3; ¿análisis? ¡100%! #2"
    md = _report(tmp_path, "markdown", title, buyer=title)
    assert f"Buyer: {title}\n" in md


@pytest.mark.parametrize("fmt", ["text", "markdown", "json"])
@pytest.mark.parametrize(
    "bad",
    ["\x1b[2J", "\x00", "\x07", "\x7f", "\x9b2J", "\u202e", "\u200b", "\ufeff", "\ud800"],
)
def test_control_format_and_surrogate_characters_never_reach_output(
    tmp_path: Path, fmt: str, bad: str
) -> None:
    hostile = f"antes{bad}despues"
    out = _report(tmp_path, fmt, hostile, buyer=hostile, number=hostile)
    assert not _controls(out)
    assert "antes" in out and "despues" in out
    assert "Servicio normal" in out or fmt == "markdown"
    assert "2-2026" in out


def test_newlines_and_tabs_become_spaces_in_json(tmp_path: Path) -> None:
    data = json.loads(_report(tmp_path, "json", "a\tb\nc\u2028d"))
    assert "a b c d" in [t["title"] for t in data["tenders"]]


def test_json_keeps_markup_as_data(tmp_path: Path) -> None:
    title = "<b>[x](y)</b> & *z*"
    data = json.loads(_report(tmp_path, "json", title))
    assert title in [t["title"] for t in data["tenders"]]


def test_lone_surrogate_does_not_abort_printing(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    _report(tmp_path, "text", "a\ud800b")
    args = ["--profile", str(PROFILE), "--ted", str(tmp_path / "ted.json")]
    assert main([*args, "--today", "2026-11-04"]) == 0
    out = capfd.readouterr().out
    assert "| ab\n" in out and "Servicio normal" in out


@pytest.mark.parametrize(
    "address", ["x@_evil.example.com", "x@_.evil.com", "x@.evil.com", "x@*evil.example.com"]
)
def test_email_is_split_even_when_the_domain_gets_escaped(address: str) -> None:
    assert "x<!-- -->@" in markdown(address)


@pytest.mark.parametrize(
    ("title", "shown"),
    [("Lote #", r"Lote \#"), ("Lote ###", r"Lote \###"), ("#", r"\#"), ("C#", "C#")],
)
def test_heading_keeps_trailing_hashes(tmp_path: Path, title: str, shown: str) -> None:
    assert f"TED:{NUMBER} - {shown}\n" in _report(tmp_path, "markdown", title)


def _deep() -> list[object]:
    value: list[object] = []
    for _ in range(200_000):
        value = [value]
    return value


@pytest.mark.parametrize("field", ["notice-title", "buyer-name", "publication-number"])
def test_deeply_nested_field_is_an_issue_for_that_notice_only(
    monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    good: dict[str, object] = {"publication-number": "2-2026", "notice-title": {"spa": "ok"}}
    nested: dict[str, object] = {
        "notice-title": {"spa": _deep()},
        "buyer-name": {"spa": [_deep()]},
        "publication-number": _deep(),
    }
    bad = {**good, "publication-number": "1-2026", field: nested[field]}
    # Built in memory: how deep json.loads itself can go differs between Python versions.

    def loads(_: bytes) -> dict[str, object]:
        return {"notices": [bad, good]}

    monkeypatch.setattr(json, "loads", loads)

    result = parse_ted(b"")

    assert [t.id for t in result.tenders] == ["2-2026"]
    assert len(result.issues) == 1


@pytest.mark.parametrize("depth", [60_000, 1_000_000])
def test_very_deep_input_never_raises(depth: int) -> None:
    nest = "[" * depth + "]" * depth
    result = parse_ted(f'{{"notices": [{{"notice-title": {{"spa": {nest}}}}}]}}')
    assert not result.tenders and len(result.issues) == 1


@pytest.mark.parametrize("fmt", ["text", "markdown", "json"])
def test_unencodable_character_does_not_abort_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    title = "Año → 😀"
    _report(tmp_path, "text", title)
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", newline="\n"))
    args = ["--profile", str(PROFILE), "--ted", str(tmp_path / "ted.json")]

    assert main([*args, "--today", "2026-11-04", "--format", fmt]) == 0
    sys.stdout.flush()

    out = raw.getvalue().decode("cp1252")
    assert r"Año \u2192 \ud83d\ude00" in out and "2-2026" in out
    if fmt == "json":
        assert title in [t["title"] for t in json.loads(out)["tenders"]]
