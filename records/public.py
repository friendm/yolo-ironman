"""Public, indexable pages of recent permits: one per area and one per area and lead type.

They show enough to be useful and to rank (counts by lead type, recent permits with street, type, value
and contractor name) and hold back what the digest sells: house numbers and contractor phone numbers.
Each page offers the free digest for its area and lead type.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta
from functools import lru_cache
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.cache import cache_page

from digests.models import STATE_NAMES, jurisdiction_choices
from permits.leads import TARGETS, targets_for, work_and_detail

from .models import Permit

WINDOW_DAYS = 30
SHOWN = 50
CACHE_SECONDS = 3600
_HOUSE_NUMBER = re.compile(r"^\s*\d+[A-Z]?(-\d+)?\s+")


def target_slug(key: str) -> str:
    return key.replace("_", "-")


def target_from_slug(slug: str) -> str | None:
    key = slug.replace("-", "_")
    return key if key in TARGETS else None


def _split(jurisdiction: str) -> tuple[str, str]:
    name, _, state = jurisdiction.rpartition(", ")
    return (name, state) if name and len(state) == 2 else (jurisdiction, "")


def area_url(jurisdiction: str, target: str | None = None) -> str:
    name, state = _split(jurisdiction)
    args = [state.lower() or "us", slugify(name)]
    if target:
        return reverse("public:area_target", args=[*args, target_slug(target)])
    return reverse("public:area", args=args)


@lru_cache(maxsize=1)
def _areas_cached(_stamp: int) -> dict[tuple[str, str], str]:
    areas = {}
    for _group, options in jurisdiction_choices():
        for value, _label in options:
            name, state = _split(value)
            areas[(state.lower() or "us", slugify(name))] = value
    return areas


def areas() -> dict[tuple[str, str], str]:
    """(state slug, area slug) -> jurisdiction, refreshed hourly (new regional areas appear in the data)."""
    return _areas_cached(int(timezone.now().timestamp() // CACHE_SECONDS))


def street_only(address: str) -> str:
    """'1926 DUNHILL DR CHARLOTTE NC 28205' -> 'DUNHILL DR CHARLOTTE NC 28205'."""
    return _HOUSE_NUMBER.sub("", address or "").strip()


_FIELDS = ("record_type", "description", "name", "status_date", "opened_date", "address", "job_value")


def _recent(jurisdiction: str):
    """The last WINDOW_DAYS of an area's permits: only the columns the page shows (never the raw source data)."""
    cutoff = timezone.now().date() - timedelta(days=WINDOW_DAYS)
    qs = Permit.objects.filter(jurisdiction=jurisdiction).filter(
        Q(opened_date__gte=cutoff) | Q(status_date__gte=cutoff)
    )
    for word in settings.DIGEST_EXCLUDE_TYPE_WORDS:
        qs = qs.exclude(record_type__icontains=word)
    return qs.order_by("-status_date", "-opened_date", "-record_id").values(
        *_FIELDS, "contractor__name", "contractor__license_number"
    )


def _summary_key(jurisdiction: str) -> str:
    # The date is in the key: the 30-day window moves at midnight even when nothing new arrives.
    return f"area-summary:v2:{timezone.localdate().isoformat()}:{slugify(jurisdiction)}"


def build_summary(jurisdiction: str) -> dict:
    """Everything the area page and all its lead-type pages show, from one pass over the area's permits:
    the count per lead type, and the latest SHOWN rows and total for the whole area and for each type."""
    counts: Counter[str] = Counter()
    rows: dict[str, list[dict]] = {"": []}
    totals: Counter[str] = Counter()
    for p in _recent(jurisdiction).iterator(chunk_size=500):
        tags = targets_for(p["record_type"], p["description"], p["name"])
        if not tags:
            continue
        counts.update(tags)
        row = None
        for bucket in ("", *tags):
            totals[bucket] += 1
            shown = rows.setdefault(bucket, [])
            if len(shown) < SHOWN:
                if row is None:
                    work, detail = work_and_detail(p["record_type"], p["description"])
                    row = {
                        "date": p["status_date"] or p["opened_date"],
                        "type": work,
                        "labels": [TARGETS[t][0] for t in tags],
                        "street": street_only(p["address"]),
                        "value": p["job_value"],
                        "contractor": p["contractor__name"] or "",
                        # Shown on the Reddit landing page only; the area pages keep to the name.
                        "license": p["contractor__license_number"] or "",
                        "description": detail,
                    }
                shown.append(row)
    return {"counts": dict(counts), "rows": rows, "totals": dict(totals)}


def area_summary(jurisdiction: str, refresh: bool = False) -> dict:
    """build_summary, cached for CACHE_SECONDS and shared by the area page and every lead-type page."""
    key = _summary_key(jurisdiction)
    summary = None if refresh else cache.get(key)
    if summary is None:
        summary = build_summary(jurisdiction)
        cache.set(key, summary, CACHE_SECONDS * 2)
    return summary


def warm_summaries() -> int:
    """Rebuild every area's summary (run after each ingest), so no visitor waits for one. Returns the count."""
    for jurisdiction in areas().values():
        area_summary(jurisdiction, refresh=True)
    return len(areas())


def _page(request, state: str, area: str, target: str | None):
    jurisdiction = areas().get((state, area))
    if jurisdiction is None:
        raise Http404("No such area")
    summary = area_summary(jurisdiction)
    counts = summary["counts"]
    rows = summary["rows"].get(target or "", [])
    total = summary["totals"].get(target or "", 0)
    name, st = _split(jurisdiction)
    label = TARGETS[target][0] if target else None
    context = {
        "jurisdiction": jurisdiction,
        "area_name": name,
        "state_name": STATE_NAMES.get(st, st),
        "target": target,
        "target_label": label,
        "target_who": TARGETS[target][1] if target else None,
        "rows": rows,
        "total": total,
        "window_days": WINDOW_DAYS,
        "by_target": [
            {"key": k, "label": TARGETS[k][0], "count": counts[k], "url": area_url(jurisdiction, k)}
            for k in TARGETS
            if counts.get(k)
        ],
        "area_page": area_url(jurisdiction),
        "reports_url": reverse("reports:area", args=[state, area]),
        "leaderboard_url": reverse("leaderboards:area", args=[state, area]),
        "signup_url": reverse("free_signup")
        + "?"
        + urlencode({"area": jurisdiction, **({"target": target} if target else {})}),
    }
    from .structured import breadcrumbs, to_jsonld

    crumbs = [("Permits", reverse("public:index")), (name, area_url(jurisdiction))]
    if target:
        crumbs.append((label, area_url(jurisdiction, target)))
    context["jsonld"] = to_jsonld(breadcrumbs(crumbs))
    return render(request, "public/area.html", context)


@cache_page(CACHE_SECONDS)
def area(request, state, area):
    return _page(request, state, area, None)


@cache_page(CACHE_SECONDS)
def area_target(request, state, area, target):
    key = target_from_slug(target)
    if key is None:
        raise Http404("No such lead type")
    return _page(request, state, area, key)


@cache_page(CACHE_SECONDS)
def index(request):
    groups = [
        (group, [{"name": label, "url": area_url(value)} for value, label in options])
        for group, options in jurisdiction_choices()
    ]
    return render(request, "public/index.html", {"groups": groups})


@cache_page(CACHE_SECONDS)
def sitemap(request):
    """Every public page with the date it last changed (search engines use it to decide what to re-crawl)."""
    today = timezone.localdate()
    entries: list[tuple[str, object]] = [(settings.SITE_URL + reverse("public:index"), today)]
    for jurisdiction in areas().values():
        entries.append((settings.SITE_URL + area_url(jurisdiction), today))
        entries.extend((settings.SITE_URL + area_url(jurisdiction, k), today) for k in TARGETS)
    from .contractor_pages import sitemap_entries as contractor_entries
    from .leaderboard import sitemap_entries as leaderboard_entries
    from .reports import sitemap_entries as report_entries

    entries.extend(leaderboard_entries())
    entries.extend(contractor_entries())
    entries.extend(report_entries())
    body = "".join(
        f"<url><loc>{url}</loc>" + (f"<lastmod>{day.isoformat()}</lastmod>" if day else "") + "</url>"
        for url, day in entries
    )
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>'
    return HttpResponse(xml, content_type="application/xml")


def robots(request):
    lines = [
        "User-agent: *",
        "Disallow: /account/",
        "Disallow: /billing/",
        "Disallow: /digest/",
        f"Sitemap: {settings.SITE_URL}{reverse('sitemap')}",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")
