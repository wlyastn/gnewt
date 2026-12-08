import json

import pytest

from gnewt._cli import main

from .google import OLDER, link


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
