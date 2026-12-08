"""Google News RSS feeds"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from ._clean import clean_title
from ._errors import GnewtError


@dataclass(frozen=True, slots=True)
class Entry:
    """One feed item as Google lists it"""

    title: str
    link: str
    publisher: str
    publisher_url: str
    published: datetime | None


def parse(content: bytes) -> list[Entry]:
    """Every item in an RSS document, raises GnewtError for anything else"""
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        root = None
    if root is None or root.tag != "rss":
        raise GnewtError("Google News answered with something other than a feed")
    return [entry for item in root.iter("item") if (entry := _entry(item))]


def _entry(item: ET.Element) -> Entry | None:
    link = (item.findtext("link") or "").strip()
    if not link:
        return None
    source = item.find("source")
    publisher = (source.text or "").strip() if source is not None else ""
    return Entry(
        title=clean_title(item.findtext("title") or "", publisher),
        link=link,
        publisher=publisher,
        publisher_url=source.get("url", "") if source is not None else "",
        published=_published(item.findtext("pubDate")),
    )


def _published(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    # a -0000 offset parses as naive
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)
