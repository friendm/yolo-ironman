import logging
from datetime import date, timedelta

import sentry_sdk
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from permits.sources import SOURCES, daily_sources
from records import ingest

DEFAULT_SOURCES = daily_sources()
log = logging.getLogger(__name__)
# Sentry Crons: an alert if the daily run fails, or doesn't check in at all (no-op without SENTRY_DSN).
MONITOR = {
    "schedule": {"type": "crontab", "value": "0 11 * * *"},
    "checkin_margin": 60,
    "max_runtime": 180,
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
        failures = []
        for key in opts["source"] or DEFAULT_SOURCES:
            # Sources posted late (weekly PDFs) always look back further, unless --since was given.
            lookback = getattr(SOURCES[key], "min_lookback_days", 0)
            source_since = since if opts["since"] else min(since, until - timedelta(days=lookback))
            try:
                run = ingest.run(key, source_since, until)
                self.stdout.write(f"{key}: {run.fetched} fetched, {run.created} new")
            except Exception as exc:
                failures.append(key)
                self.stderr.write(f"{key}: failed: {exc}")
                log.exception("ingest of %s failed", key)  # one Sentry issue per broken source
        if failures:
            raise CommandError(f"failed: {', '.join(failures)}")
