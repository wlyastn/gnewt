"""Headline and URL cleanup"""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

# what utf-8 punctuation turns into when read as latin-1
_MOJIBAKE = ("\u00c2", "\u00c3", "\u00e2")

_TRACKING = frozenset({"fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "ocid", "cmpid"})


def clean_title(title: str, publisher: str) -> str:
    """Headline without Google's " - Publisher" suffix, other dashes stay"""
    title = fix_mojibake(title).strip()
    if not publisher:
        return title
    return title.removesuffix(f" - {publisher}").rstrip()


def fix_mojibake(text: str) -> str:
    """Undo UTF-8 read as Latin-1, only when text round trips cleanly"""
    if not any(marker in text for marker in _MOJIBAKE):
        return text
    try:
        return text.encode("latin-1").decode()
    except UnicodeError:
        return text


def canonical(url: str) -> str:
    """URL without tracking parameters or fragment, scheme and host lowercased

    Query is filtered as raw text, so parameters kept are byte for byte.
    """
    parts = urlsplit(url.strip())
    query = "&".join(
        pair for pair in parts.query.split("&") if pair and not _tracking(pair.partition("=")[0])
    )
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, query, ""))


def _tracking(key: str) -> bool:
    key = key.lower()
    return key.startswith("utm_") or key in _TRACKING
