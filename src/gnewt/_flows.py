"""Searches and decodes as sans-IO flows

A flow is a generator that yields the requests it needs, receives their
responses in order (None where every attempt failed) and returns its result.
Client and AsyncClient drive the same flows, so neither holds any logic.
"""

from __future__ import annotations

import logging
from collections.abc import Generator, MutableMapping, Sequence
from datetime import UTC, date, datetime
from typing import TypeVar

import httpx

from . import _google, _token
from ._clean import canonical
from ._errors import GnewtError, Incomplete
from ._feed import Entry
from ._models import Article, Decoded, Method
from ._query import DateLike, Edition, Window

T = TypeVar("T")

Flow = Generator[list[httpx.Request], list[httpx.Response | None], T]

Cache = MutableMapping[str, tuple[str, Method]]
"""Article URL and method by token, safe to keep since tokens never change"""

log = logging.getLogger("gnewt")

_OLDEST = datetime.min.replace(tzinfo=UTC)


def search(
    query: str,
    edition: Edition,
    cache: Cache,
    *,
    when: str | None,
    after: DateLike | None,
    before: DateLike | None,
    exhaustive: bool,
    decode: bool,
) -> Flow[list[Article]]:
    window = Window.of(when, after, before, exhaustive=exhaustive)
    if not exhaustive:
        [response] = yield [_google.search_request(query, edition, window)]
        return (yield from _articles(_google.entries(response), edition, cache, decode))
    entries, failed = yield from _days(query, edition, window)
    articles = yield from _articles(entries, edition, cache, decode)
    if failed:
        # the days that worked are decoded and handed back, not thrown away
        raise Incomplete(articles, list(failed)) from next(iter(failed.values()))
    return articles


def headlines(
    topic: str | None, edition: Edition, cache: Cache, *, decode: bool
) -> Flow[list[Article]]:
    [response] = yield [_google.headlines_request(topic, edition)]
    return (yield from _articles(_google.entries(response), edition, cache, decode))


def decode(links: Sequence[str], cache: Cache) -> Flow[list[Decoded]]:
    found = yield from resolve(links, Edition(), cache)
    return [found[link] for link in links]


def resolve(links: Sequence[str], edition: Edition, cache: Cache) -> Flow[dict[str, Decoded]]:
    """Each link's article URL, cheapest method first"""
    found: dict[str, Decoded] = {}
    pending: dict[str, list[str]] = {}
    for link in dict.fromkeys(links):
        token = _token.token(link)
        if token is None:
            method = Method.FAILED if _token.is_google(link) else Method.DIRECT
            found[link] = Decoded(link, link, method)
            continue
        # older tokens decode locally, no request
        if token not in cache and (url := _token.embedded_url(token)):
            cache[token] = (canonical(url), Method.BASE64)
        if token in cache:
            found[link] = Decoded(link, *cache[token])
        else:
            # grouped by token so a story listed twice is looked up once
            pending.setdefault(token, []).append(link)

    if pending:
        yield from _lookup(list(pending), edition, cache)

    failed = 0
    for token, group in pending.items():
        hit = cache.get(token)
        failed += hit is None
        for link in group:
            found[link] = Decoded(link, *hit) if hit else Decoded(link, link, Method.FAILED)
    if failed:
        log.warning("%d of %d articles could not be decoded", failed, len(pending))
    return found


def _lookup(tokens: list[str], edition: Edition, cache: Cache) -> Flow[None]:
    """Resolves opaque tokens into the cache, a page each then a POST per batch"""
    pages = yield [_google.page_request(token, edition) for token in tokens]
    # lookups only work with the ceid google itself uses, es-419 rather than es
    edition = _google.answered(pages, edition)
    # a page without a signature drops out here and ends up failed
    signed: list[_google.Signed] = [
        (token, *sig)
        for token, page in zip(tokens, pages, strict=True)
        if (sig := _google.signature(page))
    ]
    size = _google.LOOKUP_BATCH
    batches = [signed[start : start + size] for start in range(0, len(signed), size)]
    answers = yield [_google.lookup_request(batch, edition) for batch in batches]
    for batch, answer in zip(batches, answers, strict=True):
        urls = _google.lookup_results(answer)
        for number, (token, _, _) in enumerate(batch, 1):
            if number in urls:
                cache[token] = (canonical(urls[number]), Method.LOOKUP)


def _days(
    query: str, edition: Edition, window: Window
) -> Flow[tuple[list[Entry], dict[date, GnewtError]]]:
    """Feed entries of each day in a window, and the error of each day that failed

    Spans longer than a day return a sample that thins as span widens, well
    before the feed fills, so each day gets its own search.
    """
    days = window.dates()
    responses = yield [_google.search_request(query, edition, Window.day(day)) for day in days]
    entries: dict[str, Entry] = {}
    failed: dict[date, GnewtError] = {}
    for day, response in zip(days, responses, strict=True):
        try:
            listed = _google.entries(response)
        except GnewtError as error:
            failed[day] = error
            continue
        if len(listed) >= _google.FEED_CAP:
            log.warning(
                "%s hit the %d result cap, some articles are missing", day, _google.FEED_CAP
            )
        entries.update((entry.link, entry) for entry in listed)
    return list(entries.values()), failed


def _articles(
    entries: list[Entry], edition: Edition, cache: Cache, decode: bool
) -> Flow[list[Article]]:
    """Articles newest first, one per URL"""
    if decode:
        found = yield from resolve([entry.link for entry in entries], edition, cache)
    else:
        found = {entry.link: Decoded(entry.link, entry.link, Method.SKIPPED) for entry in entries}

    articles: list[Article] = []
    seen: set[str] = set()
    for entry in sorted(entries, key=lambda entry: entry.published or _OLDEST, reverse=True):
        result = found[entry.link]
        # syndicated copies often share a url, newest wins
        if result.url in seen:
            continue
        seen.add(result.url)
        articles.append(
            Article(
                title=entry.title,
                url=result.url,
                publisher=entry.publisher,
                publisher_url=entry.publisher_url,
                published=entry.published,
                link=entry.link,
                method=result.method,
            )
        )
    return articles
