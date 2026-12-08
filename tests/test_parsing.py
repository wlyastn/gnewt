from datetime import UTC, date, datetime

import pytest

from gnewt import GnewtError
from gnewt._clean import canonical, clean_title, fix_mojibake
from gnewt._feed import parse
from gnewt._query import Edition, Window
from gnewt._token import embedded_url, token

from .google import OLDER, Item, link, opaque, rss


def test_token_from_article_and_read_links() -> None:
    assert token(link("abc")) == "abc"
    assert token("https://news.google.com/read/abc") == "abc"
    assert token("https://news.google.com/topics/abc") is None
    assert token("https://www.reuters.com/articles/abc") is None


def test_older_tokens_carry_their_url() -> None:
    assert embedded_url(OLDER) == "https://www.bbc.com/news/articles/cjjjnxdv188o"


def test_opaque_and_malformed_tokens_carry_none() -> None:
    assert embedded_url(opaque("x")) is None
    assert embedded_url("not base64!") is None
    assert embedded_url("CBMi") is None


def test_feed_items_parse_clean() -> None:
    feed = rss(Item("Trial misses endpoint - Reuters", "abc"))
    [entry] = parse(feed)
    assert entry.title == "Trial misses endpoint"
    assert entry.link == link("abc")
    assert entry.publisher == "Reuters"
    assert entry.publisher_url == "https://www.reuters.com"
    assert entry.published == datetime(2026, 11, 30, 13, 10, 4, tzinfo=UTC)


@pytest.mark.parametrize("content", [b"<html>unusual traffic</html>", b"not xml"])
def test_anything_but_a_feed_raises(content: bytes) -> None:
    with pytest.raises(GnewtError):
        parse(content)


def test_titles_keep_their_own_dashes() -> None:
    assert clean_title("Climate action - UNEP - UN News", "UN News") == "Climate action - UNEP"
    assert clean_title("Shelf filing - and after", "Reuters") == "Shelf filing - and after"
    assert clean_title("Plain", "") == "Plain"


def test_mojibake_is_repaired_only_when_it_round_trips() -> None:
    assert fix_mojibake("Insmed\u00e2\u0080\u0099s") == "Insmed\u2019s"
    assert fix_mojibake("ch\u00e2teau") == "ch\u00e2teau"


def test_canonical_drops_tracking_and_keeps_the_rest_verbatim() -> None:
    url = "HTTPS://Example.COM/a?id=1&utm_source=x&q=a%20b&fbclid=y#top"
    assert canonical(url) == "https://example.com/a?id=1&q=a%20b"


def test_edition_params() -> None:
    assert Edition("en", "GB").params == {"hl": "en-GB", "gl": "GB", "ceid": "GB:en"}


def test_window_operators_and_days() -> None:
    window = Window.of(None, "2026-11-01", date(2026, 11, 4), exhaustive=True)
    assert window.operators == "after:2026-11-01 before:2026-11-04"
    assert [str(Window.day(day)) for day in window.dates()] == [
        "after:2026-11-01 before:2026-11-02",
        "after:2026-11-02 before:2026-11-03",
        "after:2026-11-03 before:2026-11-04",
    ]
    with pytest.raises(ValueError):
        Window.of("7d", None, None, exhaustive=False).dates()


@pytest.mark.parametrize(
    ("when", "after", "before", "exhaustive"),
    [
        ("7d", "2026-11-01", None, False),
        (None, None, None, True),
        (None, "2026-11-02", "2026-11-01", False),
    ],
)
def test_invalid_windows_raise(
    when: str | None, after: str | None, before: str | None, exhaustive: bool
) -> None:
    with pytest.raises(ValueError):
        Window.of(when, after, before, exhaustive=exhaustive)
