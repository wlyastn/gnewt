"""Article tokens in news.google.com links

A token is base64 over a small protobuf message whose field 4 is a string.
Tokens issued before mid 2024 carry the article URL there and decode with no
request. Newer ones carry an opaque ID that only Google can resolve.
"""

from __future__ import annotations

import base64
from urllib.parse import urlsplit

GOOGLE_NEWS = "news.google.com"

# field 1 as varint 19, then the tag of field 4, a length-delimited string
_HEADER = b"\x08\x13\x22"


def is_google(link: str) -> bool:
    return urlsplit(link).hostname == GOOGLE_NEWS


def token(link: str) -> str | None:
    """Token in a news.google.com/rss/articles/<token> or /read/<token> link"""
    parts = urlsplit(link)
    if parts.hostname != GOOGLE_NEWS:
        return None
    segments = parts.path.rstrip("/").split("/")
    if len(segments) < 2 or segments[-2] not in ("articles", "read"):
        return None
    return segments[-1] or None


def embedded_url(value: str) -> str | None:
    """Article URL an older token carries, None for an opaque one"""
    try:
        # google strips the padding
        data = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except ValueError:
        return None
    if not data.startswith(_HEADER):
        return None
    try:
        length, start = _varint(data, len(_HEADER))
        text = data[start : start + length].decode()
    except (IndexError, UnicodeDecodeError):
        return None
    return text if text.startswith(("http://", "https://")) else None


def _varint(data: bytes, index: int) -> tuple[int, int]:
    """Protobuf varint at index, and the index just past it"""
    value = shift = 0
    while True:
        byte = data[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, index
        shift += 7
