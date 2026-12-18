from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

STATE_NAMES = {
    "AZ": "Arizona",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DC": "District of Columbia",
    "FL": "Florida",
    "GA": "Georgia",
    "IL": "Illinois",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "MA": "Massachusetts",
    "MD": "Maryland",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MO": "Missouri",
    "NC": "North Carolina",
    "NV": "Nevada",
    "NY": "New York",
    "OH": "Ohio",
    "PA": "Pennsylvania",
    "TN": "Tennessee",
    "TX": "Texas",
    "VA": "Virginia",
    "WA": "Washington",
    "WI": "Wisconsin",
}


JURISDICTION_CHOICES_CACHE = "digests:jurisdiction-choices"


def jurisdiction_choices():
    """Areas a subscriber can pick, grouped by state: every daily source's jurisdiction, plus those in the
    database from a daily source (regional sources name the jurisdiction on each row). Areas whose sources
    are blocked (robots.txt, a login) aren't offered anywhere, even if old rows exist.

    Used on the home page, the sign-up forms and the public pages, so it's cached for an hour (and cleared after
    each ingest): new areas only appear when a scraper finds one."""
    from django.core.cache import cache

    choices = cache.get(JURISDICTION_CHOICES_CACHE)
    if choices is None:
        choices = _jurisdiction_choices()
        cache.set(JURISDICTION_CHOICES_CACHE, choices, 3600)
    return choices


def _jurisdiction_choices():
    from permits.sources import SOURCES, daily_sources, state_of
    from records.models import Permit

    names = {SOURCES[k].jurisdiction for k in daily_sources() if not getattr(SOURCES[k], "jurisdiction_field", None)}
    # order_by() drops Permit's default ordering: Django adds ordering columns to SELECT DISTINCT, which would
    # make every permit row distinct and load the whole table instead of a few dozen names.
    rows = Permit.objects.filter(source__in=daily_sources()).order_by().values_list("jurisdiction", flat=True)
    names |= set(rows.distinct())
    groups: dict[str, list[tuple[str, str]]] = {}
    for name in sorted(names):
        state = state_of(name)
        label = name[: -len(state) - 2] if state else name
        groups.setdefault(STATE_NAMES.get(state, state or "Other"), []).append((name, label))
    return sorted(groups.items())


def metro_area_choices():
    """The same areas, grouped by metro area (what a subscriber picks from: one metro's cities and counties).
    In a metro that crosses state lines (Washington, DC) each area keeps its state so they read clearly."""
    from permits.metros import metro_of
    from permits.metros import name as metro_name

    groups: dict[str, list[tuple[str, str]]] = {}
    for _state, options in jurisdiction_choices():
        for value, label in options:
            key = metro_of(value)
            groups.setdefault(metro_name(key) or "Other areas", []).append((value, label))
    for group, options in groups.items():
        if len({value.rsplit(",", 1)[-1] for value, _ in options}) > 1 and group != "Other areas":
            groups[group] = [(value, value) for value, _ in options]
        groups[group].sort(key=lambda o: o[1])
    return sorted(groups.items(), key=lambda g: (g[0] == "Other areas", g[0]))


class DigestPreference(models.Model):
    DAILY = "daily"
    WEEKLY = "weekly"
    FREQUENCIES = [(DAILY, "Daily"), (WEEKLY, "Weekly (Mondays)")]
    # A run a few hours early still counts as due, so a cron that drifts doesn't skip a day.
    INTERVALS = {DAILY: timedelta(hours=20), WEEKLY: timedelta(days=6, hours=20)}

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="digest")
    jurisdictions = models.JSONField(
        default=list, blank=True, help_text="Areas to include; none chosen means no digest."
    )
    frequency = models.CharField(max_length=10, choices=FREQUENCIES, default=DAILY)
    keywords = models.CharField(
        max_length=300,
        blank=True,
        help_text="Comma-separated. Only permits whose type, name or description contains one of these.",
    )
    targets = models.JSONField(
        default=list,
        blank=True,
        help_text="Kinds of leads to include (keys of permits.leads.TARGETS); none chosen means every permit.",
    )
    contractors = models.ManyToManyField(
        "records.Contractor",
        blank=True,
        related_name="followers",
        help_text="Contractors followed: their new permits are included wherever they are.",
    )
    is_enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user} ({self.frequency})"

    @property
    def keyword_list(self) -> list[str]:
        return [k.strip() for k in self.keywords.split(",") if k.strip()]

    def is_due(self, now, frequency: str | None = None) -> bool:
        """`frequency` overrides the subscriber's choice (the free plan is weekly whatever they picked)."""
        frequency = frequency or self.frequency
        # Weekly digests go out on Mondays only, the first one included: a new subscriber gets the welcome email
        # (digest.send_welcome) straight away, then the regular digest from the next Monday.
        if frequency == self.WEEKLY and timezone.localtime(now).weekday() != 0:
            return False
        return self.last_sent_at is None or now - self.last_sent_at >= self.INTERVALS[frequency]
