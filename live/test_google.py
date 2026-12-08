"""Checks against the real Google News, run nightly rather than in CI

These catch Google changing a format the fake in tests/ still speaks. Each
check is a handful of requests, about 15 in all.
"""

from collections.abc import Iterator

import pytest

from gnewt import Client, Method, Topic


@pytest.fixture(scope="module")
def news() -> Iterator[Client]:
    with Client() as client:
        yield client


def test_search_feed_parses(news: Client) -> None:
    articles = news.search("health", when="1d", decode=False)
    assert articles, "an English search for 'health' over a day came back empty"
    assert all(a.link.startswith("https://news.google.com/rss/articles/") for a in articles)


def test_opaque_tokens_decode(news: Client) -> None:
    links = [a.link for a in news.search("health", when="1d", decode=False)][:10]
    decoded = news.decode_all(links)
    looked_up = [d for d in decoded if d.method in (Method.LOOKUP, Method.FAILED)]
    failed = [d for d in looked_up if d.method is Method.FAILED]

    assert looked_up, "no opaque tokens to test, Google may have changed token formats"
    # a couple can fail on a good day, batchexecute breaking fails all of them
    assert len(failed) <= 2, f"{len(failed)} of {len(looked_up)} lookups failed"


def test_non_english_edition_follows_its_redirect(news: Client) -> None:
    assert news.search("salud", when="1d", decode=False, language="es", country="MX")


def test_headlines_feed_parses(news: Client) -> None:
    assert news.headlines(Topic.HEALTH, decode=False)
