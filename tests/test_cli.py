import json

import pytest

from gnewt import Client
from gnewt._cli import main

from .google import OLDER, Google, Item, link, rss


def test_decode_prints_json_lines(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["decode", link(OLDER)]) == 0
    row = json.loads(capsys.readouterr().out)
    assert row == {
        "link": link(OLDER),
        "url": "https://www.bbc.com/news/articles/cjjjnxdv188o",
        "method": "base64",
    }


def test_decode_prints_csv(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--format", "csv", "decode", link(OLDER)]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "link,url,method"


def test_bad_arguments_exit_nonzero(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["search", "x", "--when", "7d", "--after", "2026-11-01"]) == 1
    assert "when cannot be combined" in capsys.readouterr().err


def test_incomplete_search_prints_what_it_found(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    google = Google(
        feeds={"x after:2026-11-01 before:2026-11-02": rss(Item("One", OLDER))},
        down={"x after:2026-11-02 before:2026-11-03"},
    )
    transport = google.transport()
    monkeypatch.setattr("gnewt._transport.backoff", lambda strikes, response: 0.0)
    monkeypatch.setattr(
        "gnewt._cli.Client", lambda **options: Client(**options, transport=transport)
    )
    days = ["--after", "2026-11-01", "--before", "2026-11-03", "--exhaustive"]
    code = main(["--interval", "0", "search", "x", *days])

    out, err = capsys.readouterr()
    assert code == 1
    assert [json.loads(line)["title"] for line in out.splitlines()] == ["One"]
    assert "2026-11-02" in err
