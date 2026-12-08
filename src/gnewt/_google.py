"""Google News endpoints, the requests gnewt sends and how it reads answers

An opaque token resolves in two steps. Its article page carries a signature
and timestamp, and a batchexecute call to the Fbv4je RPC trades all three for
the article URL. Signatures are bound to their token, so each token costs one
page, but one POST carries many calls.

batchexecute is undocumented. Everything depending on its shape lives here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence

import httpx

from ._errors import GnewtError, RateLimited
from ._feed import Entry, parse
from ._query import Edition, Window

BASE = "https://news.google.com"
FEED_CAP = 100
LOOKUP_BATCH = 20

_RPC = "Fbv4je"
_SIGNATURE = re.compile(r'data-n-a-sg="([^"]+)"')
_TIMESTAMP = re.compile(r'data-n-a-ts="(\d+)"')

Signed = tuple[str, str, int]
"""Token, signature, timestamp"""


def search_request(query: str, edition: Edition, window: Window) -> httpx.Request:
    params = {"q": f"{query} {window.operators}".strip(), **edition.params}
    return httpx.Request("GET", f"{BASE}/rss/search", params=params)


def headlines_request(topic: str | None, edition: Edition) -> httpx.Request:
    path = f"/rss/headlines/section/topic/{topic}" if topic else "/rss"
    return httpx.Request("GET", BASE + path, params=edition.params)


def entries(response: httpx.Response | None) -> list[Entry]:
    """Items of a feed response, raises on anything that is not a feed"""
    if response is None:
        raise GnewtError("Google News did not respond")
    if response.status_code == 429:
        raise RateLimited("Google News is rate limiting this client")
    if response.status_code != 200:
        raise GnewtError(f"Google News answered HTTP {response.status_code}")
    return parse(response.content)


def page_request(token: str, edition: Edition) -> httpx.Request:
    """Article page carrying a token's signature"""
    # /rss/ is the lightest of the page variants, about 125 kb gzipped
    return httpx.Request("GET", f"{BASE}/rss/articles/{token}", params=edition.params)


def answered(responses: Sequence[httpx.Response | None], asked: Edition) -> Edition:
    """Edition Google answered in, its spelling of ceid can differ from the one asked"""
    ceid = next((r.url.params.get("ceid", "") for r in responses if r is not None), "")
    country, _, language = ceid.partition(":")
    return Edition(language, country) if language else asked


def signature(response: httpx.Response | None) -> tuple[str, int] | None:
    if response is None or response.status_code != 200:
        return None
    text = response.text
    sig, stamp = _SIGNATURE.search(text), _TIMESTAMP.search(text)
    return (sig.group(1), int(stamp.group(1))) if sig and stamp else None


def lookup_request(batch: Sequence[Signed], edition: Edition) -> httpx.Request:
    """One POST with a call per token, numbered from 1"""
    calls = [
        [_RPC, json.dumps(_garturlreq(token, sig, stamp, edition)), None, str(number)]
        for number, (token, sig, stamp) in enumerate(batch, 1)
    ]
    return httpx.Request(
        "POST",
        f"{BASE}/_/DotsSplashUi/data/batchexecute",
        params={"rpcids": _RPC},
        data={"f.req": json.dumps([calls])},
        headers={"Referer": f"{BASE}/"},
    )


def lookup_results(response: httpx.Response | None) -> dict[int, str]:
    """Article URLs by call number, refused calls left out"""
    if response is None or response.status_code != 200:
        return {}
    # json comes after a )]}' guard line
    _, _, body = response.text.partition("\n\n")
    try:
        envelopes = json.loads(body)
    except ValueError:
        return {}
    found: dict[int, str] = {}
    for envelope in envelopes:
        if not (
            isinstance(envelope, list)
            and len(envelope) > 6
            and envelope[:2] == ["wrb.fr", _RPC]
            and isinstance(envelope[2], str)
        ):
            continue
        try:
            answer, number = json.loads(envelope[2]), int(envelope[6])
        except (TypeError, ValueError):
            continue
        url = answer[1] if isinstance(answer, list) and len(answer) > 1 else None
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            found[number] = url
    return found


def _garturlreq(token: str, sig: str, stamp: int, edition: Edition) -> list[object]:
    """Fbv4je payload as the Google News web app sends it"""
    # placeholders and flags copied from the web app, google checks the shape
    context = ["X", "X", ["X", "X"], None, None, 1, 1, edition.ceid, None, 1]
    context += [None, None, None, None, None, 0, 1]
    options = [context, "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0]
    return ["garturlreq", options, token, stamp, sig]
