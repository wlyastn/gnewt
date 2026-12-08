"""Google News search with real article URLs, no browser, no proxy, no API key"""

from ._client import AsyncClient, Client, decode, decode_all, headlines, search
from ._errors import GnewtError, Incomplete, RateLimited
from ._models import Article, Decoded, Method
from ._query import Topic

__version__ = "0.1.0"

__all__ = [
    "Article",
    "AsyncClient",
    "Client",
    "Decoded",
    "GnewtError",
    "Incomplete",
    "Method",
    "RateLimited",
    "Topic",
    "decode",
    "decode_all",
    "headlines",
    "search",
]
