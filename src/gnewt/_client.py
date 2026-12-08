"""Client, AsyncClient and module level shortcuts

Both clients drive the flows in _flows. Client sends requests in sequence,
AsyncClient concurrently, both paced to one per interval.
"""

from __future__ import annotations

import asyncio
import ssl
import time
from collections.abc import Iterable
from types import TracebackType
from typing import Self, TypeVar

import httpx

from . import _flows
from ._flows import Cache, Flow
from ._models import Article, Decoded
from ._query import DateLike, Edition, Topic
from ._transport import HEADERS, HOPS, Editions, Proxies, Route, pick, routes, should_retry

T = TypeVar("T")


class Client:
    """A Google News client

    interval: least seconds between requests on each route
    retries: repeats after a 429, 5xx or network error
    proxy: a proxy URL, or routes in order of preference with None for direct.
        A throttled route rests while the next one takes over.
    verify: TLS verification, an SSLContext for proxies that re-sign HTTPS
    cache: decoded URLs by token, any mutable mapping such as a shelve.Shelf
    """

    def __init__(
        self,
        *,
        interval: float = 1.0,
        retries: int = 3,
        timeout: float = 20.0,
        proxy: Proxies = None,
        verify: ssl.SSLContext | bool = True,
        cache: Cache | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._routes = [
            Route(
                httpx.Client(
                    headers=HEADERS,
                    timeout=timeout,
                    proxy=url,
                    verify=verify,
                    transport=transport,
                ),
                interval,
            )
            for url in routes(proxy)
        ]
        self._editions = Editions()
        self._retries = retries
        self._cache: Cache = {} if cache is None else cache

    def search(
        self,
        query: str,
        *,
        when: str | None = None,
        after: DateLike | None = None,
        before: DateLike | None = None,
        exhaustive: bool = False,
        decode: bool = True,
        language: str = "en",
        country: str = "US",
    ) -> list[Article]:
        """Articles matching query, newest first

        query uses Google search syntax: quotes, OR, site:. Bound it with when
        ("12h", "7d") or with after and before (dates or ISO strings).

        A search returns at most 100 articles, and spans over a day return a
        sample. exhaustive searches each day separately, one request per day.
        before then defaults to tomorrow. Days that fail every retry raise
        Incomplete, carrying the other days' articles.
        """
        flow = _flows.search(
            query,
            Edition(language, country),
            self._cache,
            when=when,
            after=after,
            before=before,
            exhaustive=exhaustive,
            decode=decode,
        )
        return self._run(flow)

    def headlines(
        self,
        topic: Topic | str | None = None,
        *,
        decode: bool = True,
        language: str = "en",
        country: str = "US",
    ) -> list[Article]:
        """Top stories, or one topic's, newest first"""
        flow = _flows.headlines(topic, Edition(language, country), self._cache, decode=decode)
        return self._run(flow)

    def decode(self, link: str) -> Decoded:
        """Article URL behind a news.google.com link"""
        return self.decode_all([link])[0]

    def decode_all(self, links: Iterable[str]) -> list[Decoded]:
        """Article URLs for many links, in order, sharing lookups"""
        return self._run(_flows.decode(list(links), self._cache))

    def close(self) -> None:
        for route in self._routes:
            route.http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def _run(self, flow: Flow[T]) -> T:
        try:
            requests = next(flow)
            while True:
                requests = flow.send([self._send(request) for request in requests])
        except StopIteration as done:
            result: T = done.value
            return result

    def _send(self, request: httpx.Request) -> httpx.Response | None:
        response = self._attempt(self._editions.apply(request))
        for _ in range(HOPS):
            moved = response and self._editions.follow(response)
            if not moved:
                break
            response = self._attempt(moved)
        return response

    def _attempt(self, request: httpx.Request) -> httpx.Response | None:
        response = None
        for _ in range(self._retries + 1):
            route = pick(self._routes)
            time.sleep(route.reserve())
            try:
                response = route.http.send(request)
            except httpx.TransportError:
                response = None
            if not should_retry(response):
                route.strikes = 0
                break
            # this route rests, the retry goes to whichever is free first
            route.rest(response)
        return response


class AsyncClient:
    """Client for asyncio, same arguments and methods"""

    def __init__(
        self,
        *,
        interval: float = 1.0,
        retries: int = 3,
        timeout: float = 20.0,
        proxy: Proxies = None,
        verify: ssl.SSLContext | bool = True,
        cache: Cache | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._routes = [
            Route(
                httpx.AsyncClient(
                    headers=HEADERS,
                    timeout=timeout,
                    proxy=url,
                    verify=verify,
                    transport=transport,
                ),
                interval,
            )
            for url in routes(proxy)
        ]
        self._editions = Editions()
        self._retries = retries
        self._cache: Cache = {} if cache is None else cache

    async def search(
        self,
        query: str,
        *,
        when: str | None = None,
        after: DateLike | None = None,
        before: DateLike | None = None,
        exhaustive: bool = False,
        decode: bool = True,
        language: str = "en",
        country: str = "US",
    ) -> list[Article]:
        flow = _flows.search(
            query,
            Edition(language, country),
            self._cache,
            when=when,
            after=after,
            before=before,
            exhaustive=exhaustive,
            decode=decode,
        )
        return await self._run(flow)

    async def headlines(
        self,
        topic: Topic | str | None = None,
        *,
        decode: bool = True,
        language: str = "en",
        country: str = "US",
    ) -> list[Article]:
        flow = _flows.headlines(topic, Edition(language, country), self._cache, decode=decode)
        return await self._run(flow)

    async def decode(self, link: str) -> Decoded:
        return (await self.decode_all([link]))[0]

    async def decode_all(self, links: Iterable[str]) -> list[Decoded]:
        return await self._run(_flows.decode(list(links), self._cache))

    async def aclose(self) -> None:
        for route in self._routes:
            await route.http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def _run(self, flow: Flow[T]) -> T:
        try:
            requests = next(flow)
            while True:
                # gather keeps order, so responses line up with requests
                requests = flow.send(list(await asyncio.gather(*map(self._send, requests))))
        except StopIteration as done:
            result: T = done.value
            return result

    async def _send(self, request: httpx.Request) -> httpx.Response | None:
        response = await self._attempt(self._editions.apply(request))
        for _ in range(HOPS):
            moved = response and self._editions.follow(response)
            if not moved:
                break
            response = await self._attempt(moved)
        return response

    async def _attempt(self, request: httpx.Request) -> httpx.Response | None:
        response = None
        for _ in range(self._retries + 1):
            route = pick(self._routes)
            await asyncio.sleep(route.reserve())
            try:
                response = await route.http.send(request)
            except httpx.TransportError:
                response = None
            if not should_retry(response):
                route.strikes = 0
                break
            # this route rests, the retry goes to whichever is free first
            route.rest(response)
        return response


def search(
    query: str,
    *,
    when: str | None = None,
    after: DateLike | None = None,
    before: DateLike | None = None,
    exhaustive: bool = False,
    decode: bool = True,
    language: str = "en",
    country: str = "US",
) -> list[Article]:
    """Client.search on a throwaway client"""
    with Client() as client:
        return client.search(
            query,
            when=when,
            after=after,
            before=before,
            exhaustive=exhaustive,
            decode=decode,
            language=language,
            country=country,
        )


def headlines(
    topic: Topic | str | None = None,
    *,
    decode: bool = True,
    language: str = "en",
    country: str = "US",
) -> list[Article]:
    """Client.headlines on a throwaway client"""
    with Client() as client:
        return client.headlines(topic, decode=decode, language=language, country=country)


def decode(link: str) -> Decoded:
    """Client.decode on a throwaway client"""
    with Client() as client:
        return client.decode(link)


def decode_all(links: Iterable[str]) -> list[Decoded]:
    """Client.decode_all on a throwaway client"""
    with Client() as client:
        return client.decode_all(links)
