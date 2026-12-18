"""Public contractor profiles: who's pulling permits, where, and for what kind of work.

Each page shows a contractor's last 90 days (permit count, areas, lead types, total job value) and recent
permits with the street but not the house number. No phone numbers: those are in Pro digests. Contractors
with fewer than MIN_INDEXED permits in the window aren't offered to search engines (thin pages).
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.views.decorators.cache import cache_page
from django.views.decorators.http import require_POST

from digests.models import STATE_NAMES, DigestPreference
from digests.plans import plan_for
from permits.leads import TARGETS, targets_for, work_and_detail

from .models import Contractor, Permit
from .narrative import city_of, contractor_summary, pretty_name
from .public import area_url, street_only

WINDOW_DAYS = 90
MIN_INDEXED = 2
SHOWN = 25
CACHE_SECONDS = 3600


def leaderboard_url(jurisdiction: str) -> str:
    from .leaderboard import leaderboard_url as url

    return url(jurisdiction)


def contractor_url(c: Contractor) -> str:
    return reverse(
        "contractors:detail", args=[(c.state or "us").lower(), f"{slugify(c.name)[:60] or 'contractor'}-{c.pk}"]
    )


def _cutoff():
    return timezone.localdate() - timedelta(days=WINDOW_DAYS)


def _recent(contractor_ids):
    cutoff = _cutoff()
    return Permit.objects.filter(contractor_id__in=contractor_ids).filter(
        Q(opened_date__gte=cutoff) | Q(status_date__gte=cutoff)
    )


def active_contractors(state: str | None = None, minimum: int = MIN_INDEXED):
    """Contractors with at least `minimum` permits in the window, most active first."""
    cutoff = _cutoff()
    recent = Q(permits__opened_date__gte=cutoff) | Q(permits__status_date__gte=cutoff)
    qs = Contractor.objects.annotate(recent=Count("permits", filter=recent, distinct=True)).filter(recent__gte=minimum)
    if state:
        qs = qs.filter(state=state.upper())
    return qs.order_by("-recent", "name")


def _similar(contractor: Contractor, areas: Counter, kinds: Counter, limit: int = 6) -> list[tuple[str, str, int]]:
    """Other contractors busiest in this contractor's main area and kind of work: (name, url, permits)."""
    if not areas:
        return []
    from .leaderboard import standings

    main_kind = next((k for k, _ in kinds.most_common() if k != "job_site"), None)
    rows = standings(areas.most_common(1)[0][0], WINDOW_DAYS, main_kind)["rows"]
    return [(pretty_name(r["c"].name), r["url"], r["n"]) for r in rows if r["c"].pk != contractor.pk][:limit]


def _has_history(jurisdictions: list[str], cutoff) -> bool:
    """Do we hold any permits for these areas from the window before? (Not yet, right after launch.)"""
    return (
        Permit.objects.filter(jurisdiction__in=jurisdictions)
        .annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__lt=cutoff, day__gte=cutoff - timedelta(days=WINDOW_DAYS))
        .exists()
    )


@cache_page(CACHE_SECONDS)
def detail(request, state, slug):
    pk = slug.rsplit("-", 1)[-1]
    if not pk.isdigit():
        raise Http404("No such contractor")
    contractor = get_object_or_404(Contractor, pk=int(pk))
    canonical = contractor_url(contractor)
    if request.path != canonical:
        return redirect(canonical, permanent=True)
    permits = list(_recent([contractor.pk]).order_by("-status_date", "-opened_date", "-record_id"))
    kinds: Counter[str] = Counter()
    areas: Counter[str] = Counter()
    cities: Counter[str] = Counter()
    total = Decimal(0)
    rows = []
    for p in permits:
        tags = targets_for(p.record_type, p.description, p.name)
        kinds.update(tags)
        areas[p.jurisdiction] += 1
        if city := city_of(p.address):
            cities[city] += 1
        total += p.job_value or 0
        if len(rows) < SHOWN:
            rows.append(
                {
                    "date": p.status_date or p.opened_date,
                    "type": work_and_detail(p.record_type, p.description)[0],
                    "labels": [TARGETS[t][0] for t in tags],
                    "street": street_only(p.address),
                    "area": p.jurisdiction,
                    "value": p.job_value,
                    "description": work_and_detail(p.record_type, p.description)[1],
                }
            )
    following = (
        request.user.is_authenticated
        and DigestPreference.objects.filter(user=request.user, contractors=contractor).exists()
    )
    cutoff = _cutoff()
    prev_count = (
        Permit.objects.filter(contractor=contractor)
        .annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__lt=cutoff, day__gte=cutoff - timedelta(days=WINDOW_DAYS))
        .count()
    )
    from .badges import badge_info

    badge = badge_info(contractor) if len(permits) >= MIN_INDEXED else {"eligible": False}
    context = {
        "badge": badge,
        "badge_url": reverse("contractors:badge", args=[state, slug]),
        "summary": contractor_summary(
            contractor.name,
            len(permits),
            WINDOW_DAYS,
            kinds,
            areas,
            cities,
            total,
            prev_count,
            has_history=_has_history(list(areas), cutoff),
        ),
        "display_name": pretty_name(contractor.name),
        "c": contractor,
        "state_name": STATE_NAMES.get(contractor.state, contractor.state),
        "count": len(permits),
        "total_value": total,
        "kinds": [(TARGETS[k][0], n) for k, n in kinds.most_common()],
        "areas": [(a, n, area_url(a), leaderboard_url(a)) for a, n in areas.most_common(8)],
        "rows": rows,
        "window_days": WINDOW_DAYS,
        "indexable": len(permits) >= MIN_INDEXED,
        "following": following,
        "follow_signup": reverse("free_signup")
        + f"?follow={contractor.pk}"
        + (f"&area={areas.most_common(1)[0][0]}" if areas else ""),
    }
    context["similar"] = _similar(contractor, areas, kinds)
    context["updated"] = contractor.last_permit_date
    context["top_area"] = areas.most_common(1)[0][0].rsplit(",", 1)[0] if areas else context["state_name"]
    from .structured import breadcrumbs, to_jsonld

    st_slug = (contractor.state or "us").lower()
    org = {
        "@type": "Organization",
        "name": pretty_name(contractor.name),
        "url": settings.SITE_URL + canonical,
        "description": context["summary"],
        "areaServed": [{"@type": "Place", "name": a} for a, _ in areas.most_common(5)],
    }
    if contractor.license_number:
        org["identifier"] = contractor.license_number
    context["jsonld"] = to_jsonld(
        org,
        breadcrumbs(
            [
                ("Contractors", reverse("contractors:index")),
                (context["state_name"], reverse("contractors:state", args=[st_slug])),
                (pretty_name(contractor.name), canonical),
            ]
        ),
    )
    return render(request, "public/contractor.html", context)


def _state_page(request, state):
    st = state.upper()
    if st not in STATE_NAMES and st != "US":
        raise Http404("No such state")
    top = list(active_contractors(None if st == "US" else st)[:100])
    return render(
        request,
        "public/contractors_state.html",
        {"state": st, "state_name": STATE_NAMES.get(st, "the US"), "top": [(c, contractor_url(c)) for c in top]},
    )


state_index = cache_page(CACHE_SECONDS)(_state_page)


@cache_page(CACHE_SECONDS)
def index(request):
    states = active_contractors().values("state").annotate(n=Count("id")).order_by("-n")
    rows = [
        {
            "name": STATE_NAMES.get(s["state"], s["state"]),
            "n": s["n"],
            "url": reverse("contractors:state", args=[s["state"].lower()]),
        }
        for s in states
        if s["state"]
    ]
    return render(request, "public/contractors_index.html", {"states": rows, "window_days": WINDOW_DAYS})


@login_required
@require_POST
def follow(request, pk):
    contractor = get_object_or_404(Contractor, pk=pk)
    pref, _ = DigestPreference.objects.get_or_create(user=request.user)
    if request.POST.get("action") == "unfollow":
        pref.contractors.remove(contractor)
        messages.success(request, f"Stopped following {contractor.name}.")
    else:
        plan = plan_for(request.user)
        if plan.max_follows is not None and pref.contractors.count() >= plan.max_follows:
            messages.error(
                request,
                f"The free plan follows up to {plan.max_follows} contractors. Unfollow one, or upgrade to Premium.",
            )
        else:
            pref.contractors.add(contractor)
            messages.success(request, f"Following {contractor.name}: their new permits will be in your digest.")
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = contractor_url(contractor)  # never send people off-site
    return redirect(next_url)


def sitemap_entries() -> list[tuple[str, object]]:
    return [(settings.SITE_URL + contractor_url(c), c.last_permit_date) for c in active_contractors()[:20000]]
