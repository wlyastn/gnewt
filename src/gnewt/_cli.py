"""The gnewt command

Results go to stdout as JSON lines or CSV, warnings to stderr.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any

from ._client import Client
from ._errors import GnewtError, Incomplete
from ._models import Article, Decoded
from ._query import Topic


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(format="gnewt: %(message)s", level=logging.WARNING)
    try:
        with Client(interval=args.interval, proxy=args.proxy) as client:
            results = _run(client, args)
    except Incomplete as error:
        # what the other days found still goes out, the exit code says it's partial
        _write([_row(article) for article in error.articles], args.format)
        print(f"gnewt: {error}", file=sys.stderr)
        return 1
    except (GnewtError, ValueError) as error:
        print(f"gnewt: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    _write([_row(result) for result in results], args.format)
    return 0


def _run(client: Client, args: argparse.Namespace) -> Sequence[Article | Decoded]:
    match args.command:
        case "search":
            return client.search(
                args.query,
                when=args.when,
                after=args.after,
                before=args.before,
                exhaustive=args.exhaustive,
                decode=args.decode,
                language=args.language,
                country=args.country,
            )
        case "headlines":
            topic = Topic(args.topic.upper()) if args.topic else None
            return client.headlines(
                topic, decode=args.decode, language=args.language, country=args.country
            )
        case _:
            # decode is the only command left
            return client.decode_all(args.links)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gnewt", description="Google News article search and collection."
    )
    parser.add_argument("--format", choices=("jsonl", "csv"), default="jsonl")
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between requests")
    parser.add_argument(
        "--proxy",
        action="append",
        help="proxy URL, repeat for fallbacks, 'direct' for no proxy",
        type=lambda value: None if value == "direct" else value,
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    search = commands.add_parser("search", help="search Google News")
    search.add_argument("query", help="Google search syntax: quotes, OR, site:")
    search.add_argument("--when", help="lookback such as 12h or 7d")
    search.add_argument("--after", help="first day, YYYY-MM-DD")
    search.add_argument("--before", help="day after the last, YYYY-MM-DD")
    search.add_argument("--exhaustive", action="store_true", help="search each day separately")
    _feed_options(search)

    headlines = commands.add_parser("headlines", help="top stories, or one topic")
    headlines.add_argument("topic", nargs="?", choices=[topic.lower() for topic in Topic])
    _feed_options(headlines)

    decode = commands.add_parser("decode", help="article URLs behind Google News links")
    decode.add_argument("links", nargs="+")
    return parser


def _feed_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--language", default="en")
    parser.add_argument("--country", default="US")
    parser.add_argument(
        "--no-decode", dest="decode", action="store_false", help="keep Google links"
    )


def _row(result: Article | Decoded) -> dict[str, Any]:
    row = asdict(result)
    if isinstance(published := row.get("published"), datetime):
        row["published"] = published.isoformat()
    return row


def _write(rows: list[dict[str, Any]], form: str) -> None:
    if form == "jsonl":
        sys.stdout.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    elif rows:
        writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
