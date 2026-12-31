"""Pick each subscriber's new permits and email them."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from itertools import groupby

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from permits.leads import TARGETS, targets_for
from records.models import Permit
from sponsors import placement

from .models import DigestPreference
from .plans import Plan, can_receive, plan_for

log = logging.getLogger(__name__)

UNSUBSCRIBE_SALT = "digests.unsubscribe"
MAX_PERMITS = 500
# Permits first seen since the last digest are new to us, but a backfill can add old ones;
# leave out anything opened longer ago than this.
MAX_AGE = timedelta(days=30)
FOLLOWED_LABEL = "Followed contractor"


def unsubscribe_token(pref: DigestPreference) -> str:
    return signing.dumps(pref.pk, salt=UNSUBSCRIBE_SALT)


def preference_from_token(token: str) -> DigestPreference | None:
    try:
        pk = signing.loads(token, salt=UNSUBSCRIBE_SALT)
    except signing.BadSignature:
        return None
    return DigestPreference.objects.filter(pk=pk).first()


def permits_for(pref: DigestPreference, now, plan: Plan | None = None, since=None):
    """New permits for this subscriber: first seen after `since` (default: their last digest)."""
    plan = plan or plan_for(pref.user)
    # A lapsed subscriber keeps their first choices; a one-metro plan only reaches its own metro.
    areas = plan.area_filter(list(pref.jurisdictions or ())[: plan.max_areas])
    targets = list(pref.targets or ())[: plan.max_targets]
    since = since or pref.last_sent_at or pref.created_at
    qs = Permit.objects.filter(first_seen_at__gt=since, first_seen_at__lte=now)
    # Recent by either date: some sources give only an issue date, and a permit can be issued
    # months after it was applied for.
    cutoff = (now - MAX_AGE).date()
    qs = qs.filter(
        Q(opened_date__isnull=True, status_date__isnull=True) | Q(opened_date__gte=cutoff) | Q(status_date__gte=cutoff)
    )
    for word in settings.DIGEST_EXCLUDE_TYPE_WORDS:
        qs = qs.exclude(record_type__icontains=word)
    if not settings.DIGEST_INCLUDE_TEMPORARY:
        qs = qs.exclude(record_id__contains="TMP-")
    followed = list(pref.contractors.values_list("pk", flat=True)[: plan.max_follows]) if pref.pk else []
    if not areas and not followed:  # nationwide is far too much for one email; areas must be chosen
        return []
    in_areas = qs.filter(jurisdiction__in=areas)
    if pref.keyword_list:
        match = Q()
        for kw in pref.keyword_list:
            match |= (
                Q(record_type__icontains=kw)
                | Q(name__icontains=kw)
                | Q(description__icontains=kw)
                | Q(contractor__name__icontains=kw)
            )
        in_areas = in_areas.filter(match)
    order = ("jurisdiction", "-opened_date", "record_id")
    wanted = set(targets)
    picked = {}
    for p in in_areas.select_related("contractor").order_by(*order):
        tags = targets_for(p.record_type, p.description, p.name)
        if wanted and not wanted.intersection(tags):
            continue
        # Shown in the email: the subscriber's own targets this permit fits (all of them if none chosen).
        p.target_labels = [TARGETS[t][0] for t in tags if not wanted or t in wanted]
        picked[p.pk] = p
    # Followed contractors: every new permit of theirs, in any area (of the plan's metro) and of any kind.
    for p in qs.filter(contractor_id__in=followed).select_related("contractor").order_by(*order):
        if not plan.covers(p.jurisdiction):
            continue
        if p.pk in picked:
            picked[p.pk].target_labels = [*picked[p.pk].target_labels, FOLLOWED_LABEL]
            continue
        p.target_labels = [FOLLOWED_LABEL]
        picked[p.pk] = p
    return sorted(
        picked.values(), key=lambda p: (p.jurisdiction, -(p.opened_date or date.min).toordinal(), p.record_id)
    )


def build_email(
    pref: DigestPreference,
    permits: list[Permit],
    plan: Plan | None = None,
    sponsor=None,
    welcome: str = "",
    quiet: bool = False,
) -> EmailMultiAlternatives:
    """The digest email. `welcome` names the period of a first email; `quiet` is the weekly "nothing new" note."""
    plan = plan or plan_for(pref.user)
    house = placement.house_ad("welcome" if welcome else "digest") if sponsor is None and plan.sponsors else None
    unsubscribe_url = settings.SITE_URL + reverse("digests:unsubscribe", args=[unsubscribe_token(pref)])
    shown = permits[: min(MAX_PERMITS, plan.max_permits or MAX_PERMITS)]
    context = {
        "plan": plan,
        "forward_url": f"{settings.SITE_URL}{reverse('free_signup')}?ref={pref.user.get_referral_code()}",
        "MAILING_ADDRESS": settings.MAILING_ADDRESS,
        "sponsor": sponsor or house,
        "sponsor_url": placement.click_url(sponsor) if sponsor else (house.url if house else None),
        "upgrade_url": settings.SITE_URL + reverse("billing:subscribe"),
        "PRICE_DISPLAY": settings.PRICE_DISPLAY,
        "PRO_ENABLED": settings.PRO_ENABLED,
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "count": len(permits),
        "shown": len(shown),
        "groups": [(j, list(ps)) for j, ps in groupby(shown, key=lambda p: p.jurisdiction)],
        "account_url": settings.SITE_URL + reverse("account"),
        "unsubscribe_url": unsubscribe_url,
        "welcome": welcome,
        "quiet": quiet and not permits,
        "areas": list(pref.jurisdictions or ()),
        "lead_types": [TARGETS[t][0] for t in (pref.targets or ()) if t in TARGETS],
        "next_digest": ("next Monday" if quiet else "Monday")
        if plan.frequency == DigestPreference.WEEKLY
        else "tomorrow",
        "preferences_url": settings.SITE_URL + reverse("digests:preferences"),
    }
    noun = f"{len(permits)} permit{'s' if len(permits) != 1 else ''}"
    if quiet and not permits:
        subject = f"Quiet week: no new permits in your areas — {settings.SITE_NAME}"
    elif welcome and not permits:
        subject = f"Welcome to {settings.SITE_NAME}: your digest is set up"
    elif welcome:
        subject = f"Welcome: {noun} from the past {welcome} — {settings.SITE_NAME}"
    else:
        subject = f"{noun.replace('permit', 'new permit', 1)} — {settings.SITE_NAME}"
    msg = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string("digests/email.txt", context),
        to=[pref.user.email],
        headers={
            "List-Unsubscribe": f"<{unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    msg.attach_alternative(render_to_string("digests/email.html", context), "text/html")
    return msg


# The welcome email shows the past week's permits, or the past month's when a quiet area had none this week.
WELCOME_PERIODS = (("week", 7), ("month", 30))


def send_welcome(user, now=None) -> str:
    """Right after someone confirms: recent permits for their areas, so the first email is useful today
    instead of next Monday. Leaves the digest schedule alone. Needs an area: someone who signed up without one
    (Google or Microsoft from the sign-in page) gets it when they pick one. With nothing to show in a quiet
    area, it says so and when the next digest comes. Returns the period it covered
    ("week" or "month"), "empty" for the email with no permits, or "" when nothing was sent."""
    now = now or timezone.now()
    pref = DigestPreference.objects.filter(user=user, is_enabled=True).first()
    if pref is None or not pref.jurisdictions or not can_receive(user):
        return ""
    plan = plan_for(user)
    period, permits = "", []
    for name, days in WELCOME_PERIODS:
        permits = permits_for(pref, now, plan, since=now - timedelta(days=days))
        if permits:
            period = name
            break
    if not permits:
        period = "month"
    sponsor = None
    if plan.sponsors and permits:
        sponsor = placement.pick(
            list(pref.jurisdictions or ())[: plan.max_areas], list(pref.targets or ())[: plan.max_targets]
        )
    try:
        build_email(pref, permits, plan, sponsor, welcome=period).send()
    except Exception:
        log.exception("welcome email to user %s failed", user.pk)  # the confirmation itself still succeeds
        return ""
    if sponsor is not None:
        placement.record_impression(sponsor)
    return period if permits else "empty"


def _has_subject(pref: DigestPreference, plan: Plan) -> bool:
    """Whether the subscriber picked something to hear about: an area their plan covers, or a contractor."""
    if plan.area_filter(list(pref.jurisdictions or ())[: plan.max_areas]):
        return True
    return pref.pk is not None and pref.contractors.exists()


def send_due(now=None, dry_run: bool = False) -> dict[str, int]:
    """Email every enabled subscriber whose digest is due: paying subscribers on their own schedule,
    confirmed free users on the free plan's. Nothing new means no email, and the window stays open
    until there is something to send."""
    now = now or timezone.now()
    stats = {"sent": 0, "quiet": 0, "empty": 0, "not_due": 0, "failed": 0, "unconfirmed": 0}
    prefs = DigestPreference.objects.filter(is_enabled=True, user__is_active=True).select_related(
        "user", "user__subscription"
    )
    for pref in prefs:
        if not can_receive(pref.user):
            stats["unconfirmed"] += 1
            continue
        plan = plan_for(pref.user)
        if not pref.is_due(now, plan.frequency):
            stats["not_due"] += 1
            continue
        permits = permits_for(pref, now, plan)
        if not permits:
            # Weekly subscribers hear from us anyway, so a slow week doesn't look like a broken service. Daily
            # ones would get one of these most days, so they get nothing; nor does anyone with no areas picked.
            weekly = (plan.frequency or pref.frequency) == DigestPreference.WEEKLY
            if not weekly or not _has_subject(pref, plan):
                stats["empty"] += 1
                continue
            if not dry_run:
                try:
                    build_email(pref, [], plan, quiet=True).send()
                except Exception:
                    log.exception("quiet-week email to user %s failed", pref.user_id)
                    stats["failed"] += 1
                    continue
                pref.last_sent_at = now
                pref.save(update_fields=["last_sent_at"])
            stats["quiet"] += 1
            continue
        if dry_run:
            stats["sent"] += 1
            continue
        sponsor = None
        if plan.sponsors:
            sponsor = placement.pick(
                list(pref.jurisdictions or ())[: plan.max_areas], list(pref.targets or ())[: plan.max_targets]
            )
        try:
            build_email(pref, permits, plan, sponsor).send()
        except Exception:
            log.exception("digest to user %s failed", pref.user_id)
            stats["failed"] += 1
            continue
        if sponsor is not None:
            placement.record_impression(sponsor)
        pref.last_sent_at = now
        pref.save(update_fields=["last_sent_at"])
        stats["sent"] += 1
    return stats
