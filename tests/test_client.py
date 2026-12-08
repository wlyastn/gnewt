import asyncio
from datetime import date

import httpx
import pytest

import gnewt
from gnewt import AsyncClient, Client, GnewtError, Incomplete, Method, RateLimited
from gnewt._transport import Route, routes

from .google import OLDER, Google, Item, link, opaque, rss


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gnewt._transport.backoff", lambda strikes, response: 0.0)


def client(google: Google) -> Client:
    return Client(interval=0, transport=google.transport())


def test_search_decodes_every_kind_of_token() -> None:
    google = Google(
        feeds={
            "copd when:1d": rss(
                Item("Old - Reuters", OLDER, published="Sun, 29 Nov 2026 10:00:00 GMT"),
                Item("New - AP", opaque("new"), publisher="AP"),
                Item("Gone - AP", opaque("gone"), publisher="AP"),
            )
        },
        urls={opaque("new"): "https://apnews.com/new?utm_source=gn"},
    )
    articles = client(google).search("copd", when="1d")

    assert [(a.title, a.url, a.method) for a in articles] == [
        ("New", "https://apnews.com/new", Method.LOOKUP),
        ("Gone", link(opaque("gone")), Method.FAILED),
        ("Old", "https://www.bbc.com/news/articles/cjjjnxdv188o", Method.BASE64),
    ]
    assert [a.resolved for a in articles] == [True, False, True]
    assert google.hits == {"search": 1, "articles": 2, "batchexecute": 1}


def test_lookups_are_batched_twenty_to_a_post() -> None:
    items = [Item(f"Story {n}", opaque(f"t{n}")) for n in range(45)]
    google = Google(
        feeds={"x": rss(*items)},
        urls={item.token: f"https://example.com/{item.token}" for item in items},
    )
    articles = client(google).search("x")

    assert len(articles) == 45 and all(a.method is Method.LOOKUP for a in articles)
    assert google.hits["articles"] == 45
    assert google.hits["batchexecute"] == 3


def test_decoding_off_sends_only_the_search() -> None:
    google = Google(feeds={"x": rss(Item("A", opaque("a")))})
    [article] = client(google).search("x", decode=False)

    assert article.method is Method.SKIPPED and article.url == article.link
    assert google.hits == {"search": 1}


def test_duplicate_urls_collapse_to_the_newest() -> None:
    google = Google(
        feeds={
            "x": rss(
                Item("Copy", opaque("a"), published="Sun, 29 Nov 2026 10:00:00 GMT"),
                Item("Original", opaque("b")),
            )
        },
        urls={opaque("a"): "https://example.com/story", opaque("b"): "https://example.com/story"},
    )
    assert [a.title for a in client(google).search("x")] == ["Original"]


def test_exhaustive_searches_each_day() -> None:
    google = Google(
        feeds={
            "x after:2026-11-01 before:2026-11-02": rss(Item("One", OLDER)),
            "x after:2026-11-02 before:2026-11-03": rss(Item("Two", opaque("b"))),
        },
        urls={opaque("b"): "https://example.com/b"},
    )
    articles = client(google).search("x", after="2026-11-01", before="2026-11-04", exhaustive=True)

    assert {a.title for a in articles} == {"One", "Two"}
    assert google.hits["search"] == 3


def test_failed_days_keep_what_the_other_days_found() -> None:
    google = Google(
        feeds={
            "x after:2026-11-01 before:2026-11-02": rss(Item("One", opaque("a"))),
            "x after:2026-11-03 before:2026-11-04": rss(Item("Three", OLDER)),
        },
        urls={opaque("a"): "https://example.com/a"},
        down={"x after:2026-11-02 before:2026-11-03"},
    )
    with pytest.raises(Incomplete) as caught:
        client(google).search("x", after="2026-11-01", before="2026-11-04", exhaustive=True)

    error = caught.value
    assert error.missing == [date(2026, 11, 2)]
    assert {(a.title, a.method) for a in error.articles} == {
        ("One", Method.LOOKUP),
        ("Three", Method.BASE64),
    }
    assert isinstance(error.__cause__, GnewtError)
    assert "2026-11-02" in str(error)


def test_every_day_failing_is_still_incomplete() -> None:
    google = Google(throttle=100)
    with pytest.raises(Incomplete) as caught:
        Client(interval=0, retries=1, transport=google.transport()).search(
            "x", after="2026-11-01", before="2026-11-03", exhaustive=True
        )

    assert caught.value.articles == []
    assert caught.value.missing == [date(2026, 11, 1), date(2026, 11, 2)]
    assert isinstance(caught.value.__cause__, RateLimited)


def test_async_client_keeps_partial_results() -> None:
    google = Google(
        feeds={"x after:2026-11-01 before:2026-11-02": rss(Item("One", OLDER))},
        down={"x after:2026-11-02 before:2026-11-03"},
    )

    async def run() -> None:
        async with AsyncClient(interval=0, transport=google.transport()) as news:
            await news.search("x", after="2026-11-01", before="2026-11-03", exhaustive=True)

    with pytest.raises(Incomplete) as caught:
        asyncio.run(run())
    assert [a.title for a in caught.value.articles] == ["One"]
    assert caught.value.missing == [date(2026, 11, 2)]


def test_throttling_is_retried() -> None:
    google = Google(feeds={"x": rss(Item("A", OLDER))}, throttle=2)
    assert len(client(google).search("x")) == 1
    assert google.hits["search"] == 3


def test_persistent_throttling_raises() -> None:
    google = Google(throttle=10)
    with pytest.raises(RateLimited):
        Client(interval=0, retries=2, transport=google.transport()).search("x")
    assert google.hits["search"] == 3


def test_throttled_route_rests_while_the_next_takes_over(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gnewt._transport.backoff", lambda strikes, response: 60.0)
    direct = Google(throttle=1)
    proxied = Google(feeds={"x": rss(Item("A", opaque("a")))}, urls={opaque("a"): "https://a.com/"})
    news = client(direct)
    news._routes = [Route(httpx.Client(transport=g.transport()), 0) for g in (direct, proxied)]

    [article] = news.search("x")

    assert article.url == "https://a.com/"
    assert direct.hits == {"search": 1}
    assert proxied.hits == {"search": 1, "articles": 1, "batchexecute": 1}


def test_route_success_clears_strikes() -> None:
    google = Google(feeds={"x": rss(Item("A", OLDER))}, throttle=2)
    news = client(google)
    news.search("x")
    assert news._routes[0].strikes == 0


def test_proxy_argument_becomes_routes() -> None:
    assert routes(None) == [None]
    assert routes("http://p:1") == ["http://p:1"]
    assert routes([None, "http://p:1"]) == [None, "http://p:1"]
    assert routes([]) == [None]


def test_edition_redirect_is_learned_once() -> None:
    google = Google(
        feeds={"x": rss(Item("A", opaque("a")))},
        urls={opaque("a"): "https://example.de/a"},
        editions={"es-MX": ("es-419", "MX:es-419")},
    )
    news = client(google)
    [article] = news.search("x", language="es", country="MX")
    news.search("x", language="es", country="MX")

    assert article.url == "https://example.de/a"
    assert google.hits == {"search": 3, "articles": 1, "batchexecute": 1}
    assert google.ceids == ["MX:es-419"]


def test_topic_headlines_follow_google_to_the_topic_feed() -> None:
    google = Google(
        feeds={"/rss/topics/CAAq": rss(Item("Health story", OLDER))},
        moved={"/rss/headlines/section/topic/HEALTH": "/rss/topics/CAAq"},
        editions={"de-DE": ("de", "DE:de")},
    )
    [article] = client(google).headlines(gnewt.Topic.HEALTH, language="de", country="DE")

    async def run() -> list[gnewt.Article]:
        async with AsyncClient(interval=0, transport=google.transport()) as news:
            return await news.headlines(gnewt.Topic.HEALTH, language="de", country="DE")

    assert article.title == "Health story"
    assert asyncio.run(run()) == [article]


def test_redirect_elsewhere_is_not_followed() -> None:
    google = Google()
    news = client(google)
    response = httpx.Response(
        302,
        headers={"Location": "https://www.google.com/sorry/index"},
        request=httpx.Request("GET", "https://news.google.com/rss/search?hl=de-DE"),
    )
    assert news._editions.follow(response) is None


def test_decoded_tokens_are_cached() -> None:
    google = Google(urls={opaque("a"): "https://example.com/a"})
    news = client(google)
    first, second = news.decode(link(opaque("a"))), news.decode(link(opaque("a")))

    assert first == second and first.url == "https://example.com/a"
    assert google.hits["articles"] == 1


def test_decode_without_network() -> None:
    assert gnewt.decode(link(OLDER)).url == "https://www.bbc.com/news/articles/cjjjnxdv188o"
    assert gnewt.decode("https://example.com/a").method is Method.DIRECT
    assert gnewt.decode("https://news.google.com/topics/x").method is Method.FAILED


def test_async_client_matches_sync() -> None:
    def google() -> Google:
        return Google(
            feeds={"x": rss(Item("A", opaque("a")), Item("B", OLDER))},
            urls={opaque("a"): "https://example.com/a"},
        )

    async def run() -> list[gnewt.Article]:
        async with AsyncClient(interval=0, transport=google().transport()) as news:
            return await news.search("x")

    assert asyncio.run(run()) == client(google()).search("x")
