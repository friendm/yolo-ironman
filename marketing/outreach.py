"""Outreach: a private sample page per prospect, and personalized emails to send from an outreach tool.

The sample page shows the prospect's own area and lead types: recent permits with street addresses and
contractor names (phones blurred; they're in Pro). Views are counted, and a signup that follows is
credited to the prospect.
"""

from __future__ import annotations

from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.db.models import F
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from permits.leads import TARGETS, short_kinds, targets_for, work_and_detail
from records.exports import recent

from .models import Prospect

SALT = "marketing.prospect-sample"
SESSION_KEY = "prospect_id"
SAMPLE_DAYS = 14
SAMPLE_ROWS = 12


def sample_url(prospect: Prospect) -> str:
    return settings.SITE_URL + reverse("marketing:sample", args=[signing.dumps(prospect.pk, salt=SALT)])


def leads_for(prospect: Prospect, days: int = SAMPLE_DAYS) -> tuple[list, int]:
    """Recent permits in the prospect's area that fit their lead types: (rows to show, how many in all)."""
    wanted = set(prospect.targets or ())
    qs = recent(days).filter(jurisdiction=prospect.area).select_related("contractor")
    rows, total = [], 0
    for p in qs.order_by("-status_date", "-opened_date", "-record_id"):
        tags = targets_for(p.record_type, p.description, p.name)
        if not tags or (wanted and not wanted.intersection(tags)):
            continue
        total += 1
        if len(rows) < SAMPLE_ROWS:
            label, detail = work_and_detail(p.record_type, p.description)
            rows.append(
                {
                    "date": p.status_date or p.opened_date,
                    "type": label,
                    "detail": detail,
                    "labels": [TARGETS[t][0] for t in tags if not wanted or t in wanted],
                    "address": p.address,
                    "value": p.job_value,
                    "contractor": p.contractor.name if p.contractor else "",
                    "has_phone": bool(p.contractor and p.contractor.phone),
                }
            )
    return rows, total


def signup_url(prospect: Prospect) -> str:
    params = [("area", prospect.area), ("utm_source", "outreach"), ("utm_campaign", f"prospect-{prospect.pk}")]
    params += [("target", t) for t in (prospect.targets or [])[: settings.FREE_MAX_TARGETS or None]]
    return reverse("free_signup") + "?" + urlencode(params)


def sample(request, token):
    try:
        pk = signing.loads(token, salt=SALT)
    except signing.BadSignature:
        raise Http404("Unknown link") from None
    prospect = Prospect.objects.filter(pk=pk).first()
    if prospect is None:
        raise Http404("Unknown link")
    if not request.user.is_staff:  # your own previews don't count as views
        Prospect.objects.filter(pk=pk).update(sample_views=F("sample_views") + 1, last_viewed_at=timezone.now())
        if prospect.status in (Prospect.NEW, Prospect.CONTACTED):
            Prospect.objects.filter(pk=pk).update(status=Prospect.VIEWED)
        request.session[SESSION_KEY] = prospect.pk
    rows, total = leads_for(prospect)
    kinds = short_kinds(prospect.targets)
    return render(
        request,
        "marketing/sample.html",
        {
            "p": prospect,
            "rows": rows,
            "total": total,
            "days": SAMPLE_DAYS,
            "kinds": kinds,
            "signup_url": signup_url(prospect),
        },
    )


def credit_signup(request, user) -> None:
    """Called at signup: mark the prospect whose sample page this visitor came from."""
    pk = request.session.get(SESSION_KEY) if hasattr(request, "session") else None
    if pk:
        Prospect.objects.filter(pk=pk, signed_up_user__isnull=True).update(
            signed_up_user=user, status=Prospect.SIGNED_UP
        )


def email_for(prospect: Prospect) -> dict[str, str]:
    """Subject and body for a first outreach email, with real numbers and examples from their area."""
    rows, total = leads_for(prospect)
    area = prospect.area.rsplit(",", 1)[0]
    kinds = short_kinds(prospect.targets)
    first = (prospect.contact_name or "").split(" ")[0] or "there"
    examples = "\n".join(
        f"- {r['date']:%b %-d}: {r['type'] or 'Permit'}, {r['address'] or area}"
        + (f" (${r['value']:,.0f})" if r["value"] else "")
        + (f", contractor {r['contractor']}" if r["contractor"] else "")
        for r in rows[:3]
        if r["date"]
    )
    subject = f"{total} {kinds} permits in {area} in the last {SAMPLE_DAYS} days"
    body = (
        f"Hi {first},\n\n"
        f"{total} {kinds} permits were issued in {area} in the last two weeks. A few of them:\n\n"
        f"{examples}\n\n"
        f"I put together a page with the rest for {prospect.company}, with the contractors on each job:\n"
        f"{sample_url(prospect)}\n\n"
        f'We send lists like this every week, free for one area. If it\'s not useful, just reply "no" and '
        f"I won't follow up.\n"
    )
    return {"subject": subject, "body": body, "total": str(total)}
