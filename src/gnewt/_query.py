"""Editions, topics and search windows"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

DateLike = date | str


class Topic(StrEnum):
    WORLD = "WORLD"
    NATION = "NATION"
    BUSINESS = "BUSINESS"
    TECHNOLOGY = "TECHNOLOGY"
    ENTERTAINMENT = "ENTERTAINMENT"
    SPORTS = "SPORTS"
    SCIENCE = "SCIENCE"
    HEALTH = "HEALTH"


@dataclass(frozen=True, slots=True)
class Edition:
    language: str = "en"
    country: str = "US"

    @property
    def ceid(self) -> str:
        return f"{self.country}:{self.language}"

    @property
    def params(self) -> dict[str, str]:
        return {"hl": f"{self.language}-{self.country}", "gl": self.country, "ceid": self.ceid}


@dataclass(frozen=True, slots=True)
class Window:
    """A span as Google's when:, after: and before: operators

    Google reads after and before as whole Pacific days, after inclusive and
    before exclusive, so adjacent windows never overlap.
    """

    when: str | None = None
    after: date | None = None
    before: date | None = None

    @classmethod
    def of(
        cls,
        when: str | None,
        after: DateLike | None,
        before: DateLike | None,
        *,
        exhaustive: bool,
    ) -> Window:
        start, end = _date(after), _date(before)
        if when and (start or end):
            raise ValueError("when cannot be combined with after or before")
        if exhaustive:
            if start is None:
                raise ValueError("an exhaustive search needs an after date")
            # before is exclusive, so tomorrow keeps today in
            end = end or date.today() + timedelta(days=1)
        if start and end and start >= end:
            raise ValueError("after must be earlier than before")
        return cls(when, start, end)

    @property
    def operators(self) -> str:
        parts = [
            f"when:{self.when}" if self.when else "",
            f"after:{self.after}" if self.after else "",
            f"before:{self.before}" if self.before else "",
        ]
        return " ".join(part for part in parts if part)

    def days(self) -> list[Window]:
        """One window per day, or just this one when open ended"""
        if self.after is None or self.before is None:
            return [self]
        one = timedelta(days=1)
        starts = (self.after + one * offset for offset in range((self.before - self.after).days))
        return [Window(after=start, before=start + one) for start in starts]

    def __str__(self) -> str:
        return self.operators or "all time"


def _date(value: DateLike | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(value)
