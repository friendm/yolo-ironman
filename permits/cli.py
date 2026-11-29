"""Command line: `python -m permits fetch <source> [--since DATE] [--until DATE]`."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

from . import accela, arcgis, output
from .accela import AccelaError, AccelaSource
from .sources import SOURCES


def _date(text: str) -> date:
    return date.fromisoformat(text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="permits", description="Fetch building permits from public sources.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("sources", help="List the sources this tool can fetch.")

    fetch = sub.add_parser("fetch", help="Fetch permits from one source.")
    fetch.add_argument("source", choices=sorted(SOURCES))
    fetch.add_argument(
        "--since",
        type=_date,
        help="First opened date to include (YYYY-MM-DD). Default: 7 days ago.",
    )
    fetch.add_argument(
        "--until",
        type=_date,
        help="Last opened date to include (YYYY-MM-DD). Default: today.",
    )
    fetch.add_argument(
        "--all",
        action="store_true",
        help="ArcGIS sources only: fetch the whole layer, ignoring dates.",
    )
    fetch.add_argument("--limit", type=int, help="Stop after this many permits.")
    fetch.add_argument(
        "--out",
        type=Path,
        default=Path("data"),
        help="Output directory (default: data/).",
    )
    fetch.add_argument("-v", "--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if getattr(args, "verbose", False) else logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    if args.command == "sources":
        for key, src in sorted(SOURCES.items()):
            kind = "accela" if isinstance(src, AccelaSource) else "arcgis"
            print(f"{key:20} {kind:7} {src.jurisdiction}")
        return 0

    source = SOURCES[args.source]
    until = args.until or date.today()
    since = args.since or until - timedelta(days=7)
    if since > until:
        print("--since is after --until", file=sys.stderr)
        return 2

    if isinstance(source, AccelaSource):
        if args.all:
            print("--all only applies to ArcGIS sources", file=sys.stderr)
            return 2
        permits = accela.fetch(source, since, until, limit=args.limit)
        stem = f"{source.key}_{since}_{until}"
    elif args.all:
        permits = arcgis.fetch(source, limit=args.limit)
        stem = f"{source.key}_all"
    else:
        permits = arcgis.fetch(source, since, until, limit=args.limit)
        stem = f"{source.key}_{since}_{until}"

    try:
        csv_path, jsonl_path, count = output.write(permits, args.out, stem)
    except AccelaError as exc:
        print(f"{source.key}: {exc}", file=sys.stderr)
        return 1
    except output.PartialOutput as exc:
        print(
            f"{source.key}: failed after {exc.count} permits ({exc.cause}); kept {exc.paths[0]}",
            file=sys.stderr,
        )
        return 1
    print(f"{count} permits -> {csv_path} and {jsonl_path}")
    return 0
