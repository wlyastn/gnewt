"""Errors gnewt raises"""


class GnewtError(Exception):
    """Google News answered with something gnewt cannot use."""


class RateLimited(GnewtError):
    """Google News kept answering 429 through every retry."""
