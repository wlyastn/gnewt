# gnewt

Google News search with real article URLs. No browser, no proxy, no API key.

```
pip install gnewt
```

```python
import gnewt

for article in gnewt.search("bronchiectasis", when="7d"):
    print(article.published, article.publisher, article.url)
```

Every result says how its URL was found, so nothing falls back silently.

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
that thins out as the span widens. A month of one topic came back as 54 articles in a
single search and 255 when searched week by week.

`exhaustive=True` searches each day separately and merges the results. One request per day.

```python
gnewt.search("copd", after="2026-01-01", before="2026-07-01", exhaustive=True)
```

Google reads `after` and `before` as Pacific days, `before` exclusive. A single day that
still hits 100 gets logged as a warning.

## Client

Module functions spin up a client per call. Hold one for anything longer, it keeps the
connection, pacing and decode cache.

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

Decoded URLs are cached by token, and tokens never change. Pass any mutable mapping to
keep them between runs:

```python
import shelve

with shelve.open("gnewt.cache") as cache, gnewt.Client(cache=cache) as news:
    ...
```

## Proxies

Not required. Useful for big backfills, or when your IP is already burned.

```python
gnewt.Client(proxy="http://user:pass@host:port")
gnewt.Client(proxy=[None, "http://proxy-a", "http://proxy-b"])
```

A list is routes in order of preference, `None` meaning direct. Each route is paced on
its own. When Google throttles one, it rests and the next takes over, and it comes back
once the rest is up, so direct carries the load until it can't and paid proxies only pick
up the overflow.

Residential proxies like Bright Data's work as is, EU exits included. A proxy that
re-signs HTTPS needs its CA passed in: `verify=ssl_context`.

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

Newer tokens hold an opaque ID. Each one needs a GET of its article page for a signature,
then the URLs come back from Google's internal `batchexecute` endpoint, 20 tokens per POST.
So a fresh search of N articles costs 1 + N + N/20 requests. At the default pace of one
request a second, 35 articles decode in about 37 seconds.

Signatures are tied to their token, so the per-article GET can't be shared. The cache is
what makes repeat runs cheap.

## Caveats

`batchexecute` is undocumented and can change without notice. When it does, results come
back `failed` rather than wrong. Upgrading gnewt should fix it, open an issue if it doesn't.

Google rate limits by IP. The default interval of 1s has held up fine. Push it lower and
you'll start seeing 429s, which get retried with backoff and raise `RateLimited` if they
don't clear.

## Development

```
uv sync
uv run pytest
uv run ruff check . && uv run mypy
```

Tests run against a fake Google that speaks the real wire formats, no network.

MIT
