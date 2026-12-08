"""Routes, pacing and retry policy shared by both clients"""

from __future__ import annotations

import random
import time
from collections.abc import Sequence
from typing import Generic, TypeVar

import httpx

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
}

Proxies = str | Sequence[str | None] | None
"""One proxy URL, or routes in order of preference where None means direct"""

H = TypeVar("H", httpx.Client, httpx.AsyncClient)

_RETRY = frozenset({429, 500, 502, 503, 504})
_EDITION = ("hl", "gl", "ceid")
_LONGEST_WAIT = 60.0
HOPS = 3
"""Redirects followed per request, an edition then a moved feed takes two"""


class Route(Generic[H]):
    """One way out to Google, direct or through a proxy, paced on its own

    Google rate limits by IP, so each route keeps its own interval. A throttled
    route rests, longer each time in a row, and its next success resets that.
    """

    def __init__(self, http: H, interval: float) -> None:
        self.http: H = http
        self.interval = interval
        self.strikes = 0
        self.free_at = 0.0
        self._next = 0.0

    def reserve(self) -> float:
        """Claims the next slot, returns seconds until it opens"""
        # reserving is synchronous, so concurrent async sends still queue in order
        now = time.monotonic()
        start = max(now, self._next, self.free_at)
        self._next = start + self.interval
        return start - now

    def rest(self, response: httpx.Response | None) -> None:
        self.strikes += 1
        self.free_at = time.monotonic() + backoff(self.strikes, response)


class Editions:
    """Google's own spelling of each edition, learned from its redirects

    Google redirects anything but its canonical hl and ceid, and the mapping
    has no rule: de-DE becomes de, es-MX becomes es-419. One hop per edition
    learns it, later requests go straight there.
    """

    def __init__(self) -> None:
        self._known: dict[tuple[str, ...], dict[str, str]] = {}

    def apply(self, request: httpx.Request) -> httpx.Request:
        known = self._known.get(_edition(request.url))
        if known is None:
            return request
        url = request.url.copy_merge_params(known)
        return httpx.Request(request.method, url, headers=request.headers, content=request.content)

    def follow(self, response: httpx.Response) -> httpx.Request | None:
        """Where a redirect within Google News leads, learning the edition on the way

        A redirect that only changes the query is an edition, kept for later
        requests. One to a new path is a moved feed, like a topic going to its
        topics/ id. Anything off news.google.com, like a captcha, isn't followed.
        """
        target = response.next_request if response.is_redirect else None
        if target is None or target.url.host != response.url.host:
            return None
        if target.url.copy_with(query=None) != response.url.copy_with(query=None):
            return target
        self._known[_edition(response.url)] = {key: target.url.params[key] for key in _EDITION}
        return self.apply(response.request)


def _edition(url: httpx.URL) -> tuple[str, ...]:
    return tuple(url.params.get(key, "") for key in _EDITION)


def routes(proxy: Proxies) -> list[str | None]:
    if proxy is None or isinstance(proxy, str):
        return [proxy]
    return list(proxy) or [None]


def pick(options: Sequence[Route[H]]) -> Route[H]:
    """First route not resting, or the one back soonest"""
    now = time.monotonic()
    ready = next((route for route in options if route.free_at <= now), None)
    return ready or min(options, key=lambda route: route.free_at)


def should_retry(response: httpx.Response | None) -> bool:
    return response is None or response.status_code in _RETRY


def backoff(strikes: int, response: httpx.Response | None) -> float:
    """Seconds to rest after strikes failures in a row, honoring a numeric Retry-After"""
    after = response.headers.get("Retry-After", "") if response is not None else ""
    if after.isdigit():
        return min(float(after), _LONGEST_WAIT)
    return min(2.0**strikes + random.random(), _LONGEST_WAIT)
