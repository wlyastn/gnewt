"""Fake Google News behind httpx.MockTransport, speaking the real wire formats"""

from __future__ import annotations

import base64
import json
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import parse_qs

import httpx

OLDER = "CBMiLmh0dHBzOi8vd3d3LmJiYy5jb20vbmV3cy9hcnRpY2xlcy9jampqbnhkdjE4OG8"
"""Older token carrying https://www.bbc.com/news/articles/cjjjnxdv188o"""


def opaque(name: str) -> str:
    """Newer style token wrapping an opaque ID"""
    payload = f"AU_yqL{name}".encode()
    raw = b"\x08\x13\x22" + bytes([len(payload)]) + payload
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def link(token: str) -> str:
    return f"https://news.google.com/rss/articles/{token}?oc=5"


@dataclass(frozen=True)
class Item:
    title: str
    token: str
    publisher: str = "Reuters"
    published: str = "Mon, 30 Nov 2026 13:10:04 GMT"


def rss(*items: Item) -> bytes:
    body = "".join(
        f"<item><title>{item.title}</title><link>{link(item.token)}</link>"
        f"<pubDate>{item.published}</pubDate>"
        f'<source url="https://www.{item.publisher.lower()}.com">{item.publisher}</source></item>'
        for item in items
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'.encode()


@dataclass
class Google:
    feeds: dict[str, bytes] = field(default_factory=dict)
    """Feed by full q parameter"""
    urls: dict[str, str] = field(default_factory=dict)
    """Article URL by opaque token"""
    editions: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Canonical hl and ceid by the hl sent, anything listed gets redirected"""
    ceids: list[str] = field(default_factory=list)
    """ceid of each lookup call received"""
    throttle: int = 0
    """Requests to answer with 429 before behaving"""
    moved: dict[str, str] = field(default_factory=dict)
    """New path by old path, answered with a 302 keeping the query"""
    down: set[str] = field(default_factory=set)
    """Full q parameters answered with 503 every time"""
    hits: Counter[str] = field(default_factory=Counter)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        kind = path.split("/")[2] if path.startswith("/rss/") else path.rsplit("/", 1)[-1]
        self.hits[kind] += 1
        if self.throttle:
            self.throttle -= 1
            return httpx.Response(429)
        if (hl := request.url.params.get("hl")) in self.editions:
            canonical, ceid = self.editions[hl]
            moved = request.url.copy_merge_params({"hl": canonical, "ceid": ceid})
            return httpx.Response(302, headers={"Location": str(moved)})
        if path in self.moved:
            moved = request.url.copy_with(path=self.moved[path])
            return httpx.Response(302, headers={"Location": str(moved)})
        if path.startswith("/rss/topics/") or path == "/rss":
            return httpx.Response(200, content=self.feeds.get(path, rss()))
        if path == "/rss/search":
            if request.url.params["q"] in self.down:
                return httpx.Response(503)
            return httpx.Response(200, content=self.feeds.get(request.url.params["q"], rss()))
        if path.startswith("/rss/articles/"):
            token = path.rsplit("/", 1)[1]
            page = f'<div data-n-a-id="{token}" data-n-a-ts="1796141536" data-n-a-sg="sig-{token}">'
            return httpx.Response(200, text=page)
        if path.endswith("/batchexecute"):
            return httpx.Response(200, text=self.answer(request))
        return httpx.Response(404)

    def answer(self, request: httpx.Request) -> str:
        form = parse_qs(request.content.decode())
        envelopes: list[list[object]] = []
        for _, payload, _, number in json.loads(form["f.req"][0])[0]:
            _, options, token, _, sig = json.loads(payload)
            self.ceids.append(options[0][7])
            url = self.urls.get(token)
            if url and sig == f"sig-{token}":
                answer = json.dumps(["garturlres", url, 1])
                envelopes.append(["wrb.fr", "Fbv4je", answer, None, None, None, number])
            else:
                envelopes.append(["wrb.fr", "Fbv4je", None, None, None, [3], number])
        return ")]}'\n\n" + json.dumps([*envelopes, ["di", 24], ["af.httprm", 23, "-1", 13]])
