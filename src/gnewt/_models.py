"""Result types"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Method(StrEnum):
    """How an article URL was found"""

    BASE64 = "base64"
    """Read from an older token, no request"""
    LOOKUP = "lookup"
    """Resolved by Google from an opaque token"""
    DIRECT = "direct"
    """Not a Google News link to begin with"""
    FAILED = "failed"
    """Not found, url is the Google News link"""
    SKIPPED = "skipped"
    """Decoding was off, url is the Google News link"""


_RESOLVED = frozenset({Method.BASE64, Method.LOOKUP, Method.DIRECT})


@dataclass(frozen=True, slots=True)
class Article:
    title: str
    url: str
    publisher: str
    publisher_url: str
    published: datetime | None
    """In UTC, date-only articles land on midnight Pacific"""
    link: str
    """news.google.com link from the feed"""
    method: Method

    @property
    def resolved(self) -> bool:
        return self.method in _RESOLVED


@dataclass(frozen=True, slots=True)
class Decoded:
    link: str
    url: str
    method: Method

    @property
    def resolved(self) -> bool:
        return self.method in _RESOLVED
