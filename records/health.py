"""Is each scraper still working? Catches the failures that don't raise an error.

A county site that changes its layout usually doesn't crash the scraper: it just starts returning nothing.
So besides failed runs, each daily source is checked against its own history (from IngestRun):

- failing: its latest run raised an error.
- stale: no new permits for longer than it normally goes (a few days for live sources, longer for sources
  posted weekly or monthly, from the source's min_lookback_days).
- dropped (live sources only): last week's new permits fell below a quarter of its weekly average over the
  4 weeks before.
- never: it has never run (a source just added, before its first daily run).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db.models import Max, Sum
from django.utils import timezone

from permits.sources import SOURCES, daily_sources

from .models import IngestRun

OK, FAILING, STALE, DROPPED, NEVER = "ok", "failing", "stale", "dropped", "never"
# A drop only counts when the source normally brings this many new permits a week (small ones are noisy).
MIN_WEEKLY_FOR_DROP = 10
DROP_RATIO = 0.25


@dataclass
class Health:
    source: str
    status: str
    detail: str
    last_run: datetime | None = None
    last_new: datetime | None = None
    week: int = 0
    weekly_avg: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status == OK


def quiet_days_allowed(key: str) -> int:
    """How long a source may go without new permits before that's suspicious."""
    lookback = getattr(SOURCES[key], "min_lookback_days", 0) or 0
    return max(4, lookback + 3)  # live sources 4-6 days, weekly PDFs ~24, monthly ~48


def _created(key: str, start: datetime, end: datetime) -> int:
    runs = IngestRun.objects.filter(source=key, started_at__gte=start, started_at__lt=end, error="")
    return runs.aggregate(n=Sum("created"))["n"] or 0


def check(key: str, now: datetime | None = None) -> Health:
    now = now or timezone.now()
    runs = IngestRun.objects.filter(source=key)
    last = runs.first()  # ordered newest first
    if last is None:
        return Health(key, NEVER, "Hasn't run yet.")
    last_new = runs.filter(created__gt=0, error="").aggregate(t=Max("started_at"))["t"]
    week = _created(key, now - timedelta(days=7), now)
    weekly_avg = _created(key, now - timedelta(days=35), now - timedelta(days=7)) / 4
    health = Health(key, OK, "", last.started_at, last_new, week, weekly_avg)
    history = runs.filter(started_at__lt=now - timedelta(days=7)).exists()  # enough to judge a drop
    # Weekly and monthly reports arrive in lumps, so a quiet week means nothing; only live sources drop.
    live = quiet_days_allowed(key) < 7

    if last.error:
        health.status, health.detail = FAILING, f"Last run failed: {last.error.splitlines()[0][:200]}"
    elif (allowed := quiet_days_allowed(key)) and (
        (last_new and now - last_new > timedelta(days=allowed))
        or (not last_new and now - runs.last().started_at > timedelta(days=allowed))
    ):
        since = f"since {last_new:%b %-d}" if last_new else "ever"
        health.status, health.detail = STALE, f"No new permits {since} (normally within {allowed} days)."
    elif live and history and weekly_avg >= MIN_WEEKLY_FOR_DROP and week < weekly_avg * DROP_RATIO:
        health.status = DROPPED
        health.detail = f"{week} new permits this week, against about {weekly_avg:.0f} a week before."
    return health


def check_all(now: datetime | None = None) -> list[Health]:
    return [check(key, now) for key in daily_sources()]
