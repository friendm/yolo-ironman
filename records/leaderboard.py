"""Contractor leaderboards per area: who pulled the most permits, with movement against the period before.

/leaderboards/<state>/<area>/?period=90&type=new_homes. Areas are the permit sources' jurisdictions:
counties where a source covers a county (Gwinnett, DeKalb, Mecklenburg ...), cities where it covers a city.
A permit counts on its issue date, or its application date when there's no issue date.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.conf import settings
from django.db.models import Count
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import cache_page

from digests.models import STATE_NAMES
from permits.leads import TARGETS, targets_for

from .contractor_pages import contractor_url
from .models import Permit
from .narrative import leaderboard_summary
from .public import _split, area_url, areas

PERIODS = {30: "30 days", 90: "90 days", 365: "12 months"}
DEFAULT_PERIOD = 90
SHOWN = 50
CACHE_SECONDS = 3600
# Kinds that come with more specific ones (a pool permit is also a home remodel).
BROAD_KINDS = {"residential_remodels", "commercial_buildouts"}


def leaderboard_url(jurisdiction: str, period: int | None = None, kind: str | None = None) -> str:
    from django.utils.text import slugify

    name, state = _split(jurisdiction)
    url = reverse("leaderboards:area", args=[state.lower() or "us", slugify(name)])
    params = {k: v for k, v in (("period", period if period != DEFAULT_PERIOD else None), ("type", kind)) if v}
    return url + ("?" + urlencode(params) if params else "")


def _permits(jurisdiction: str, start, end):
    qs = (
        Permit.objects.filter(jurisdiction=jurisdiction, contractor__isnull=False)
        .annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__gte=start, day__lte=end)
        .select_related("contractor")
    )
    for word in settings.DIGEST_EXCLUDE_TYPE_WORDS:
        qs = qs.exclude(record_type__icontains=word)
    return qs


def standings(jurisdiction: str, period: int, kind: str | None = None, today=None) -> dict:
    """Ranked contractors for the period ending today, with each one's rank in the period before."""
    today = today or timezone.localdate()
    start = today - timedelta(days=period - 1)
    prev_end, prev_start = start - timedelta(days=1), start - timedelta(days=period)

    def tally(permits):
        rows: dict[int, dict] = {}
        for p in permits:
            tags = targets_for(p.record_type, p.description, p.name)
            if kind and kind not in tags:
                continue
            r = rows.setdefault(p.contractor_id, {"c": p.contractor, "n": 0, "value": Decimal(0), "kinds": Counter()})
            r["n"] += 1
            r["value"] += p.job_value or 0
            r["kinds"].update(t for t in tags if t != "job_site")  # job-site services overlaps everything
        return sorted(rows.values(), key=lambda r: (-r["n"], -r["value"], r["c"].name))

    current = tally(_permits(jurisdiction, start, today))
    before = {r["c"].pk: i for i, r in enumerate(tally(_permits(jurisdiction, prev_start, prev_end)), start=1)}
    rows = []
    rank = 0
    last_n = None
    for i, r in enumerate(current, start=1):
        if r["n"] != last_n:  # ties share a rank
            rank, last_n = i, r["n"]
        prev = before.get(r["c"].pk)
        kinds = r["kinds"]
        # The most frequent kind; on a tie the specific one (Pools) beats the broad one (Home remodels).
        main = [max(kinds, key=lambda k: (kinds[k], k not in BROAD_KINDS))] if kinds else []
        rows.append(
            {
                "rank": rank,
                "c": r["c"],
                "url": contractor_url(r["c"]),
                "n": r["n"],
                "value": r["value"],
                "main": TARGETS[main[0]][0] if main else "",
                "move": None if prev is None else prev - rank,
                "new": prev is None and bool(before),
            }
        )
    return {
        "rows": rows,
        "has_previous": bool(before),
        "contractors": len(current),
        "permits": sum(r["n"] for r in current),
        "start": start,
        "end": today,
    }


@cache_page(CACHE_SECONDS)
def area(request, state, area):
    jurisdiction = areas().get((state, area))
    if jurisdiction is None:
        raise Http404("No such area")
    try:
        period = int(request.GET.get("period", DEFAULT_PERIOD))
    except ValueError:
        period = DEFAULT_PERIOD
    if period not in PERIODS:
        period = DEFAULT_PERIOD
    kind = request.GET.get("type") or None
    if kind and kind not in TARGETS:
        raise Http404("No such lead type")
    data = standings(jurisdiction, period, kind)
    name, st = _split(jurisdiction)
    title_kind = f"{TARGETS[kind][0]} " if kind else ""
    context = {
        **data,
        "summary": leaderboard_summary(
            _split(jurisdiction)[0],
            PERIODS[period],
            data["rows"],
            data["contractors"],
            data["permits"],
            kind,
        ),
        "rows": data["rows"][:SHOWN],
        "jurisdiction": jurisdiction,
        "area_name": name,
        "state_name": STATE_NAMES.get(st, st),
        "period": period,
        "period_name": PERIODS[period],
        "kind": kind,
        "kind_label": TARGETS[kind][0] if kind else None,
        "title_kind": title_kind,
        "periods": [(p, label, leaderboard_url(jurisdiction, p, kind)) for p, label in PERIODS.items()],
        "kinds": [("", "All work", leaderboard_url(jurisdiction, period, None))]
        + [(k, TARGETS[k][0], leaderboard_url(jurisdiction, period, k)) for k in TARGETS if k != "job_site"],
        "area_page": area_url(jurisdiction),
        "reports_page": reverse("reports:area", args=[state, area]),
        "canonical": settings.SITE_URL + leaderboard_url(jurisdiction, period, kind),
        "signup_url": reverse("free_signup") + "?" + urlencode({"area": jurisdiction, "utm_source": "leaderboard"}),
    }
    context["nearby"] = [
        (_split(j)[0], leaderboard_url(j)) for j in sorted(areas().values()) if j != jurisdiction and _split(j)[1] == st
    ][:12]
    context["updated"] = timezone.localdate()
    from .structured import breadcrumbs, to_jsonld

    context["jsonld"] = to_jsonld(
        {
            "@type": "ItemList",
            "name": f"Most permits pulled in {name}, last {PERIODS[period]}",
            "description": context["summary"],
            "itemListOrder": "https://schema.org/ItemListOrderDescending",
            "numberOfItems": len(context["rows"]),
            "itemListElement": [
                {"@type": "ListItem", "position": i, "name": r["c"].name, "url": settings.SITE_URL + r["url"]}
                for i, r in enumerate(context["rows"], start=1)
            ],
        },
        breadcrumbs(
            [
                ("Leaderboards", reverse("leaderboards:index")),
                (name, leaderboard_url(jurisdiction)),
            ]
        ),
    )
    return render(request, "public/leaderboard.html", context)


@cache_page(CACHE_SECONDS)
def index(request):
    cutoff = timezone.localdate() - timedelta(days=DEFAULT_PERIOD)
    counts = (
        Permit.objects.filter(contractor__isnull=False)
        .annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__gte=cutoff)
        .values("jurisdiction")
        .annotate(n=Count("id"), contractors=Count("contractor", distinct=True))
        .order_by("-n")
    )
    groups: dict[str, list] = {}
    for row in counts:
        name, st = _split(row["jurisdiction"])
        groups.setdefault(STATE_NAMES.get(st, st or "Other"), []).append(
            {
                "name": name,
                "n": row["n"],
                "contractors": row["contractors"],
                "url": leaderboard_url(row["jurisdiction"]),
            }
        )
    return render(request, "public/leaderboards_index.html", {"groups": sorted(groups.items())})


def sitemap_entries() -> list[tuple[str, object]]:
    cutoff = timezone.localdate() - timedelta(days=DEFAULT_PERIOD)
    busy = (
        Permit.objects.filter(contractor__isnull=False)
        .annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__gte=cutoff)
        .values("jurisdiction")
        .annotate(n=Count("id"))
        .filter(n__gte=10)
    )
    today = timezone.localdate()
    return [(settings.SITE_URL + leaderboard_url(r["jurisdiction"]), today) for r in busy]
