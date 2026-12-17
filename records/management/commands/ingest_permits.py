import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta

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
        parser.add_argument(
            "--force",
            action="store_true",
            help="Fetch even sources that already ran successfully today for the same dates.",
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
        self._warm_pages()
        if not self.failures:
            return
        summary = f"{len(self.failures)} of {len(keys)} sources failed: {', '.join(sorted(self.failures))}"
        if len(self.failures) == len(keys):
            # Nothing worked: the database, the network or the code is broken, not one site.
            raise CommandError(summary)
        # Some sources failing is normal (a site down, a feed changed). Each one is already logged to Sentry
        # and flagged by check_sources, so the run itself succeeds and the cron service isn't marked crashed.
        self.stderr.write(summary)

    def _warm_pages(self):
        """Rebuild the public area pages' data now, so the first visitor after an ingest doesn't wait for it."""
        from django.core.cache import cache

        from digests.models import JURISDICTION_CHOICES_CACHE
        from records.public import warm_summaries

        cache.delete_many([JURISDICTION_CHOICES_CACHE, "metros:jurisdictions"])  # a scraper may have found a new area
        try:
            self.stdout.write(f"warmed {warm_summaries()} area pages")
        except Exception:
            log.exception("warming the area pages failed")  # the pages still build on first visit

    def _run_one(self, key, since, until, opts):
        # Sources posted late (weekly PDFs) always look back further, unless --since was given.
        lookback = getattr(SOURCES[key], "min_lookback_days", 0)
        # A source that has never run successfully (a new database, or a source just added) starts
        # with the last BACKFILL_DAYS, so its pages and digests aren't empty for weeks.
        if not IngestRun.objects.filter(source=key, error="", finished_at__isnull=False).exists():
            lookback = max(lookback, BACKFILL_DAYS)
        source_since = since if opts["since"] else min(since, until - timedelta(days=lookback))
        if not opts["force"]:
            done = done_today(key, source_since, until)
            if done is not None:
                with self._lock:
                    self.stdout.write(
                        f"{key}: skipped, already fetched {done.since}..{done.until} today"
                        f" at {timezone.localtime(done.finished_at):%H:%M} (--force to fetch again)"
                    )
                return
        try:
            run = ingest.run(key, source_since, until)
            with self._lock:
                self.stdout.write(f"{key}: {run.fetched} fetched, {run.created} new")
        except Exception as exc:
            with self._lock:
                self.failures.append(key)
                self.stderr.write(f"{key}: failed: {exc}")
            log.exception("ingest of %s failed", key)  # one Sentry issue per broken source


def done_today(key: str, since: date, until: date) -> IngestRun | None:
    """A successful run of this source that finished today and covered since..until, if there is one.

    Running the scrapers twice in a day then costs the sites nothing: a source is skipped when a run
    today already fetched those dates. A wider request (a 30-day backfill after the daily 3-day run)
    isn't covered, so it still runs; so do sources whose earlier run failed."""
    start_of_today = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    return (
        IngestRun.objects.filter(
            source=key, error="", finished_at__gte=start_of_today, since__lte=since, until__gte=until
        )
        .order_by("-finished_at")
        .first()
    )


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
