"""Bad profile or input files end with a usage error, never a traceback."""

from __future__ import annotations

from pathlib import Path

import pytest

from open_tender_radar.cli import main

ROOT = Path(__file__).parent.parent
PROFILE = ROOT / "examples" / "profile.yaml"
TED = ROOT / "tests" / "fixtures" / "ted_search_sample.json"


def _fails(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(SystemExit) as stop:
        main(argv)
    assert stop.value.code == 2
    out = capsys.readouterr()
    assert out.out == ""
    assert "Traceback" not in out.err
    return out.err.splitlines()[-1]


@pytest.mark.parametrize(
    "content",
    [
        None,
        b"name: Espa\xf1a\n",
        b"cpv_prefixes: [72\n",
        b"- not a mapping\n",
        b"cpv_prefixes: 72\n",
        b"cpv_prefixes: ['72']\nsince: 2026-13-45\n",
        b"[" * 100_000,
        b"x: !!bool maybe\n",
        b"x: !!int ''\n",
        b"x: !!timestamp soon\n",
        b"x: " + b"1:" * 200 + b"1.0\n",
    ],
    ids=[
        "missing",
        "latin-1",
        "bad-yaml",
        "not-mapping",
        "not-a-list",
        "bad-date",
        "too-deep",
        "bool-tag",
        "int-tag",
        "time-tag",
        "overflow",
    ],
)
def test_bad_profile_exits_2(
    content: bytes | None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "broken.yaml"
    if content is not None:
        path.write_bytes(content)
    line = _fails(["--profile", str(path), "--ted", str(TED)], capsys)
    assert "--profile" in line and "broken.yaml" in line


@pytest.mark.parametrize(
    ("flag", "content"),
    [
        ("--ted", None),
        ("--ted", b"not json"),
        ("--ted", b'{"notices": 5}'),
        ("--ted", b"\xff\xfe\x00"),
        ("--placsp", None),
        ("--placsp", b"<feed><entry>"),
        ("--placsp", b"<html><body>503 Service Unavailable</body></html>"),
        ("--placsp", b'<?xml version="1.0" encoding="no-such-codec"?><feed/>'),
    ],
)
def test_bad_input_file_exits_2(
    flag: str, content: bytes | None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "broken.dat"
    if content is not None:
        path.write_bytes(content)
    out = tmp_path / "report.txt"
    argv = ["--profile", str(PROFILE), "--ted", str(TED), flag, str(path), "--out", str(out)]
    line = _fails(argv, capsys)
    assert flag in line and "broken.dat" in line
    assert not out.exists()


def test_control_characters_in_the_message_are_neutralised(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "\x1b[2Jbroken.yaml"
    line = _fails(["--profile", str(path)], capsys)
    assert "\x1b" not in line


def test_one_bad_notice_is_still_only_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "partial.json"
    path.write_bytes(b'{"notices": [{}]}')
    assert main(["--profile", str(PROFILE), "--ted", str(path)]) == 0
    assert "1 skipped" in capsys.readouterr().out


def test_notice_numbered_like_a_file_marker_is_only_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "partial.json"
    path.write_bytes(b'{"notices": [{"publication-number": "<response>"}]}')
    assert main(["--profile", str(PROFILE), "--ted", str(path)]) == 0
    assert "1 skipped" in capsys.readouterr().out
