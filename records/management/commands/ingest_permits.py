import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import sentry_sdk
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, connections
from django.utils import timezone

from permits.sources import SOURCES, daily_sources, host_of
from records import ingest
from records.models import IngestRun

DEFAULT_SOURCES = daily_sources()
BACKFILL_DAYS = 30
WORKERS = 8
log = logging.getLogger(__name__)
# Sentry Crons: an alert if the daily run fails, or doesn't check in at all (no-op without SENTRY_DSN).
MONITOR = {
    "schedule": {"type": "crontab", "value": "0 11 * * *"},
    "checkin_margin": 60,
    "max_runtime": 240,  # a first-run 30-day backfill of every source can take a couple of hours
    "timezone": "UTC",
}


class Command(BaseCommand):
    help = "Fetch permits from the scrapers and merge them into the database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source", action="append", choices=sorted(SOURCES), help="Repeatable. Default: all current sources."
        )
        parser.add_argument("--since", type=date.fromisoformat)
        parser.add_argument("--until", type=date.fromisoformat)
        parser.add_argument(
            "--days",
            type=int,
            default=3,
            help="Without --since, look back this many days (default 3, to catch late postings).",
        )
        parser.add_argument(
            "--workers",
            type=int,
            default=WORKERS,
            help=f"Sources fetched at once (default {WORKERS}). Two sources on the same website never run together.",
        )

    def handle(self, *args, **opts):
        if opts["source"] or opts["since"]:  # a manual run isn't the daily job
            return self._run(opts)
        with sentry_sdk.monitor(monitor_slug="daily-ingest", monitor_config=MONITOR):
            return self._run(opts)

    def _run(self, opts):
        until = opts["until"] or timezone.localdate()
        since = opts["since"] or until - timedelta(days=opts["days"])
        if since > until:
            raise CommandError("--since is after --until")
        keys = opts["source"] or DEFAULT_SOURCES
        groups = group_sources(keys)
        workers = max(1, min(opts["workers"], len(groups)))
        if connection.vendor == "sqlite" or connection.in_atomic_block:
            # SQLite allows one writer at a time, so parallel merges would only wait on each other; and
            # worker threads have their own connections, which can't see a caller's open transaction.
            workers = 1
        self.failures: list[str] = []
        self._lock = threading.Lock()

        def run_group(group: list[str]) -> None:
            try:
                for key in group:
                    self._run_one(key, since, until, opts)
            finally:
                if workers > 1:
                    connections.close_all()  # this thread's own database connection

        if workers == 1:
            for group in groups:
                run_group(group)
        else:
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ingest") as pool:
                list(pool.map(run_group, groups))
        if self.failures:
            raise CommandError(f"failed: {', '.join(sorted(self.failures))}")

    def _run_one(self, key, since, until, opts):
        # Sources posted late (weekly PDFs) always look back further, unless --since was given.
        lookback = getattr(SOURCES[key], "min_lookback_days", 0)
        # A source that has never run successfully (a new database, or a source just added) starts
        # with the last BACKFILL_DAYS, so its pages and digests aren't empty for weeks.
        if not IngestRun.objects.filter(source=key, error="", finished_at__isnull=False).exists():
            lookback = max(lookback, BACKFILL_DAYS)
        source_since = since if opts["since"] else min(since, until - timedelta(days=lookback))
        try:
            run = ingest.run(key, source_since, until)
            with self._lock:
                self.stdout.write(f"{key}: {run.fetched} fetched, {run.created} new")
        except Exception as exc:
            with self._lock:
                self.failures.append(key)
                self.stderr.write(f"{key}: failed: {exc}")
            log.exception("ingest of %s failed", key)  # one Sentry issue per broken source


def group_sources(keys) -> list[list[str]]:
    """Split sources into groups that may run in parallel: sources sharing a website (politeness) or a
    jurisdiction (the same permit rows) land in one group and run one after another, in the given order.
    The biggest groups come first so the slowest chain starts right away."""
    parent = {key: key for key in keys}

    def root(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    first_by: dict[tuple[str, str], str] = {}
    for key in keys:
        source = SOURCES[key]
        for tag in (("host", host_of(source)), ("jurisdiction", getattr(source, "jurisdiction", ""))):
            if not tag[1]:
                continue
            if tag in first_by:
                parent[root(key)] = root(first_by[tag])
            else:
                first_by[tag] = key
    groups: dict[str, list[str]] = {}
    for key in keys:
        groups.setdefault(root(key), []).append(key)
    return sorted(groups.values(), key=len, reverse=True)
