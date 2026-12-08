# gnewt

Google News search with real article URLs. No browser or API key needed, proxies optional.

```
pip install gnewt
```

```python
import gnewt

for article in gnewt.search("bronchiectasis", when="7d"):
    print(article.published, article.publisher, article.url)
```

Each article records how gnewt got its URL. `resolved` is False when it fell back to the
Google link.

```python
article.url  # https://www.reuters.com/...
article.method  # Method.LOOKUP
article.resolved  # True
```

| method    | meaning                                         |
|-----------|-------------------------------------------------|
| `base64`  | read straight from an older token, no request   |
| `lookup`  | resolved by Google from a newer, opaque token   |
| `direct`  | wasn't a Google link to begin with              |
| `failed`  | not found, `url` is the Google link             |
| `skipped` | decoding was off, `url` is the Google link      |

## Decoding links you already have

```python
gnewt.decode("https://news.google.com/rss/articles/CBMi...")
# Decoded(link='https://news.google.com/...', url='https://www.bbc.com/...', method=<Method.BASE64>)

gnewt.decode_all(links)  # shares lookups across the batch
```

## Past 100 results

Google caps a search at 100 articles, and for spans longer than a day it returns a sample
that thins out as the span widens. Searching one topic over a month gave 54 articles in a
single search and 255 week by week.

`exhaustive=True` searches each day separately and merges the results. One request per day.

```python
gnewt.search("copd", after="2026-01-01", before="2026-07-01", exhaustive=True)
```

Google reads `after` and `before` as Pacific days, `before` exclusive. If a single day
still hits 100, that day is capped too and gnewt logs a warning.

A day that fails through every retry doesn't cost you the rest. gnewt decodes what the
other days found, then raises `Incomplete` with those articles and the days to search
again:

```python
try:
    articles = news.search("copd", after="2026-01-01", exhaustive=True)
except gnewt.Incomplete as error:
    articles, missing = error.articles, error.missing
```

The CLI writes what it found and exits 1, with the missing days on stderr.

## Client

Module functions open a new client per call. For more than one call, hold a client: it
keeps the connection, pacing and decode cache between them.

```python
with gnewt.Client(interval=1.0, retries=3) as news:
    news.search('"heart failure" site:statnews.com', when="30d")
    news.headlines(gnewt.Topic.HEALTH, country="GB")
```

Async takes the same arguments:

```python
async with gnewt.AsyncClient() as news:
    articles = await news.search("copd", when="1d")
```

The client caches decoded URLs by token, and a token's URL doesn't change. Pass any
mutable mapping to keep the cache between runs:

```python
import shelve

with shelve.open("gnewt.cache") as cache, gnewt.Client(cache=cache) as news:
    ...
```

## Proxies

You don't need one. They help with big backfills, or when Google is already throttling
your IP.

```python
gnewt.Client(proxy="http://user:pass@host:port")
gnewt.Client(proxy=[None, "http://proxy-a", "http://proxy-b"])
```

A list gives routes in order of preference, with `None` for a direct connection. gnewt
paces each route on its own. When Google throttles a route, gnewt rests it and sends
requests to the next one, then goes back once the rest is over. With `[None, proxy]`, the
proxy only gets requests while direct is resting.

If your proxy re-signs HTTPS, like a corporate TLS inspector or mitmproxy, pass its CA in:
`verify=ssl_context`.

From the CLI: `--proxy direct --proxy http://...`.

## CLI

```
gnewt search "copd" --when 7d
gnewt search "copd" --after 2026-01-01 --exhaustive --format csv > copd.csv
gnewt headlines technology
gnewt decode https://news.google.com/rss/articles/CBMi...
```

JSON lines by default, `--format csv` for CSV. Warnings go to stderr.

## How decoding works

Feed links look like `news.google.com/rss/articles/<token>`. The token is base64 protobuf.

Tokens from before mid 2024 hold the article URL itself, so they decode offline.

Newer tokens hold an opaque ID. gnewt GETs each token's article page for a signature, then
POSTs the signatures to Google's internal `batchexecute` endpoint, 20 tokens at a time,
and gets the URLs back. A fresh search of N articles costs 1 + N + N/20 requests. At the
default pace of one request a second, 35 articles decode in about 37 seconds.

Each signature only works for its own token, so gnewt can't share the GET between
articles. With a cache, gnewt skips tokens it has already decoded.

## Caveats

Google doesn't document `batchexecute` and can change it any time. If it does, results
come back `failed` rather than wrong. Upgrading gnewt should fix it, open an issue if it
doesn't.

Google rate limits by IP. At the default 1s interval, a ten-day exhaustive search (141
articles, 158s) never got throttled. Go lower and you risk 429s. gnewt retries those with
backoff and raises `RateLimited` if they don't clear, or `Incomplete` in an exhaustive
search.

## Development

```
uv sync
uv run pytest
uv run ruff check . && uv run mypy
```

Tests use a fake Google that serves the real wire formats, with no network.
`uv run pytest live` runs a few checks against the real Google News, about 15 requests.
CI runs them nightly and opens an issue when one fails.

MIT
