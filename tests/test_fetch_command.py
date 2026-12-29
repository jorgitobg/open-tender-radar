"""The fetch-ted command with a fake transport."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from open_tender_radar.adapters.ted import parse_ted
from open_tender_radar.adapters.ted_fetch import FetchError
from open_tender_radar.cli import main as screen
from open_tender_radar.demo import run as demo
from open_tender_radar.fetch_ted import main

ARGS = ["--country", "ESP", "--cpv", "72000000", "--since", "2026-12-01"]
PAGE = {
    "totalNoticeCount": 1,
    "notices": [
        {
            "publication-number": "1-2026",
            "notice-title": {"spa": "Servicio de software"},
            "classification-cpv": ["72000000"],
        }
    ],
}


class Fake:
    def __init__(self, reply: bytes | FetchError) -> None:
        self.reply = reply

    def post(self, url: str, body: bytes) -> bytes:
        if isinstance(self.reply, FetchError):
            raise self.reply
        return self.reply


def test_written_file_is_read_by_the_parser_and_the_screening_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "ted.json"
    assert main([*ARGS, "--out", str(out)], Fake(json.dumps(PAGE).encode())) == 0
    parsed = parse_ted(out.read_bytes())
    assert [t.id for t in parsed.tenders] == ["1-2026"]
    assert not parsed.issues
    assert "wrote 1 notices" in capsys.readouterr().err
    profile = Path(__file__).parents[1] / "examples" / "profile.yaml"
    assert screen(["--profile", str(profile), "--ted", str(out)]) == 0
    assert "TED:1-2026" in capsys.readouterr().out


def test_fetch_error_is_reported_and_leaves_the_file_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "ted.json"
    out.write_text("previous")
    error = FetchError("TED answered HTTP 503")
    assert main([*ARGS, "--out", str(out)], Fake(error)) == 1
    assert capsys.readouterr().err == "fetch-ted: TED answered HTTP 503\n"
    assert out.read_text() == "previous"


def test_unwritable_output_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "missing" / "ted.json"
    assert main([*ARGS, "--out", str(out)], Fake(json.dumps(PAGE).encode())) == 1
    assert "cannot write" in capsys.readouterr().err


def test_truncation_is_warned(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    page = {"notices": PAGE["notices"] * 250, "totalNoticeCount": 900}
    args = [*ARGS, "--out", str(tmp_path / "t.json"), "--max-pages", "1"]
    assert main(args, Fake(json.dumps(page).encode())) == 0
    assert "page cap" in capsys.readouterr().err


@pytest.mark.parametrize(
    "bad",
    [
        ["--country", "ESP OR 1=1"],
        ["--cpv", "72*"],
        ["--since", "20261201"],
        ["--since", "2026-13-01"],
        ["--max-pages", "0"],
    ],
)
def test_bad_input_exits_2_before_any_request(tmp_path: Path, bad: list[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main([*ARGS, "--out", str(tmp_path / "t.json"), *bad], Fake(FetchError("requested")))
    assert caught.value.code == 2


def test_module_entry_point_dispatches_the_command() -> None:
    run = subprocess.run(
        [sys.executable, "-m", "open_tender_radar", "fetch-ted", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--country" in run.stdout


def test_demo_stays_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network used")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    assert demo() == 0


@pytest.mark.parametrize("error", [OSError(28, "No space left on device"), KeyboardInterrupt()])
def test_a_failed_write_keeps_the_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    out = tmp_path / "ted.json"
    out.write_text("previous")

    def fail(fd: int) -> None:
        raise error

    monkeypatch.setattr(os, "fsync", fail)
    args = [*ARGS, "--out", str(out)]
    if isinstance(error, OSError):
        assert main(args, Fake(json.dumps(PAGE).encode())) == 1
    else:
        with pytest.raises(KeyboardInterrupt):
            main(args, Fake(json.dumps(PAGE).encode()))
    assert out.read_text() == "previous"
    assert list(tmp_path.iterdir()) == [out]


def test_replacing_keeps_the_mode_and_a_symlink(tmp_path: Path) -> None:
    real = tmp_path / "real.json"
    real.write_text("previous")
    real.chmod(0o640)
    link = tmp_path / "ted.json"
    link.symlink_to(real)
    assert main([*ARGS, "--out", str(link)], Fake(json.dumps(PAGE).encode())) == 0
    assert link.is_symlink()
    assert real.stat().st_mode & 0o777 == 0o640
    assert parse_ted(real.read_bytes()).tenders


def test_a_short_page_with_more_reported_is_warned(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = {**PAGE, "totalNoticeCount": 9}
    assert main([*ARGS, "--out", str(tmp_path / "t.json")], Fake(json.dumps(page).encode())) == 0
    assert "reported 9 notices but returned 1" in capsys.readouterr().err


@pytest.mark.parametrize(("pages", "advice"), [(1, "raise --max-pages"), (60, "cannot fetch")])
def test_page_cap_advice_is_possible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], pages: int, advice: str
) -> None:
    page = {"notices": PAGE["notices"] * 250, "totalNoticeCount": 20000}
    args = [*ARGS, "--out", str(tmp_path / "t.json"), "--max-pages", str(pages)]
    assert main(args, Fake(json.dumps(page).encode())) == 0
    err = capsys.readouterr().err
    assert advice in err
    assert ("raise --max-pages" in err) == (pages < 60)
