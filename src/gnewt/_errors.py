"""Errors gnewt raises"""

from __future__ import annotations

from datetime import date

from ._models import Article


class GnewtError(Exception):
    """Google News answered with something gnewt cannot use."""


class RateLimited(GnewtError):
    """Google News kept answering 429 through every retry."""


class Incomplete(GnewtError):
    """Days of an exhaustive search that failed through every retry

    articles holds what every other day found, decoded as usual, and missing
    the days to search again. The first day's error is the cause.
    """

    def __init__(self, articles: list[Article], missing: list[date]) -> None:
        days = ", ".join(map(str, missing))
        super().__init__(f"{len(missing)} days failed through every retry: {days}")
        self.articles = articles
        self.missing = missing
