import logging

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from billing.stripe_sync import StripeNotConfigured
from config.ratelimit import limit_posts

from . import payments
from .forms import OrderForm
from .models import SponsorDay
from .placement import CLICK_SALT, REPORT_SALT, sponsor_from

log = logging.getLogger(__name__)


def click(request, token):
    """Count the click, then go to the sponsor's own link (never one taken from the request)."""
    sponsor = sponsor_from(token, CLICK_SALT)
    if sponsor is None:
        raise Http404("Unknown link")
    if request.method == "GET":
        SponsorDay.bump(sponsor, timezone.localdate(), "clicks")
    return HttpResponseRedirect(sponsor.link_url)


def image(request, pk, name):
    """A sponsor's image, read from storage. The random file name is the key; it changes on every upload,
    so the response can be cached for a long time."""
    from django.http import FileResponse

    from .models import Sponsor

    sponsor = get_object_or_404(Sponsor.objects.exclude(image=""), pk=pk)
    if sponsor.image.name.rsplit("/", 1)[-1] != name:
        raise Http404("Unknown image")
    try:
        handle = sponsor.image.open("rb")
    except (FileNotFoundError, OSError) as exc:
        raise Http404("Image missing") from exc
    content_type = "image/png" if name.endswith(".png") else "image/jpeg"
    response = FileResponse(handle, content_type=content_type)
    response["Cache-Control"] = "public, max-age=2592000, immutable"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


def report(request, token):
    """The sponsor's own results page; the signed link is the password."""
    sponsor = sponsor_from(token, REPORT_SALT)
    if sponsor is None:
        raise Http404("Unknown report")
    days = list(sponsor.days.all())
    totals = sponsor.totals()
    rate = (100 * totals["clicks"] / totals["impressions"]) if totals["impressions"] else 0
    return render(request, "sponsors/report.html", {"sponsor": sponsor, "days": days, "totals": totals, "rate": rate})


def _advertising_open():
    """The Advertise page exists only while ADVERTISE_ENABLED is on."""
    if not settings.ADVERTISE_ENABLED:
        raise Http404("Advertising isn't open yet")


@limit_posts("sponsor_order")
def advertise(request):
    _advertising_open()
    form = OrderForm(request.POST or None, request.FILES or None)
    preview = None
    if request.method == "POST" and form.is_valid() and request.POST.get("action") == "preview":
        preview = form.cleaned_data  # shown beside the form; nothing is saved until they continue
        if preview.get("image"):  # browsers can't keep a chosen file across page loads
            messages.info(request, "Looks good. Choose your image again before you continue to payment.")
    elif request.method == "POST" and form.is_valid():
        sponsor = form.save()
        try:
            return redirect(payments.checkout_url(sponsor))
        except (stripe.StripeError, StripeNotConfigured):
            log.exception("Sponsor checkout failed")
            messages.error(request, "We couldn't reach the payment provider. Please try again.")
    return render(
        request,
        "sponsors/advertise.html",
        {
            "form": form,
            "audience": audience(),
            "weekly": settings.SPONSOR_WEEKLY_PRICE_CENTS / 100,
            "p": preview or (form.data if form.is_bound else {}),
            "previewed": preview is not None,
        },
    )


def thanks(request):
    session_id = request.GET.get("session_id", "")
    sponsor = None
    if session_id:
        try:
            sponsor = payments.sync_session(session_id)
        except (stripe.StripeError, StripeNotConfigured):
            log.exception("Could not sync sponsor checkout")  # the webhook will catch up
    context = {"sponsor": sponsor}
    if sponsor and sponsor.paid_at:
        from marketing.tracking import conversion, reddit_event

        context["conversion"] = conversion(
            "GOOGLE_ADS_SPONSOR_LABEL", value=sponsor.price_cents / 100, transaction_id=session_id
        )
        reddit_event(request, "Purchase", value=sponsor.price_cents / 100, conversion_id=session_id)
    return render(request, "sponsors/thanks.html", context)


def audience() -> list[dict]:
    """Free-digest subscribers by area (what a sponsor reaches) and last month's permits there."""
    from datetime import timedelta

    from django.db.models import Count, Q

    from digests.models import DigestPreference
    from records.models import Permit

    counts: dict[str, int] = {}
    prefs = DigestPreference.objects.filter(
        is_enabled=True, user__is_active=True, user__email_confirmed_at__isnull=False
    ).exclude(user__subscription__status__in=["active", "trialing"])
    for areas in prefs.values_list("jurisdictions", flat=True):
        for area in (areas or [])[: settings.FREE_MAX_AREAS]:
            counts[area] = counts.get(area, 0) + 1
    cutoff = timezone.localdate() - timedelta(days=30)
    permits = dict(
        Permit.objects.filter(Q(opened_date__gte=cutoff) | Q(status_date__gte=cutoff))
        .values("jurisdiction")
        .annotate(n=Count("id"))
        .values_list("jurisdiction", "n")
    )
    rows = [{"area": a, "subscribers": n, "permits": permits.get(a, 0)} for a, n in counts.items()]
    return sorted(rows, key=lambda r: (-r["subscribers"], r["area"]))[:25]


# Exact rendering of an ad in a sample digest, for staff reviewing orders. It's the real email template
# (inline styles), so this one response allows inline styles; everything in it is escaped.
EMAIL_PREVIEW_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src * data:; frame-ancestors 'none'; base-uri 'none'"
)


def sample_digest_html(sponsor) -> str:
    from django.template.loader import render_to_string
    from django.urls import reverse

    from digests.plans import free_plan
    from records.exports import recent

    area = (sponsor.areas or [None])[0]
    qs = recent(30).select_related("contractor").order_by("-status_date", "-opened_date")
    permits = list((qs.filter(jurisdiction=area) if area else qs)[:6])
    from itertools import groupby

    from permits.leads import TARGETS, targets_for

    for p in permits:
        p.target_labels = [TARGETS[t][0] for t in targets_for(p.record_type, p.description, p.name)][:2]
    context = {
        "SITE_NAME": settings.SITE_NAME,
        "PRICE_DISPLAY": settings.PRICE_DISPLAY,
        "MAILING_ADDRESS": settings.MAILING_ADDRESS,
        "plan": free_plan(),
        "sponsor": sponsor,
        "sponsor_url": sponsor.link_url,
        "count": len(permits),
        "shown": len(permits),
        "groups": [(j, list(ps)) for j, ps in groupby(permits, key=lambda p: p.jurisdiction)],
        "upgrade_url": settings.SITE_URL + reverse("billing:subscribe"),
        "account_url": settings.SITE_URL + reverse("account"),
        "unsubscribe_url": "#",
        "forward_url": "#",
    }
    return render_to_string("digests/email.html", context)


@staff_member_required
def email_preview(request, pk):
    from django.http import HttpResponse

    from .models import Sponsor

    sponsor = get_object_or_404(Sponsor, pk=pk)
    response = HttpResponse(sample_digest_html(sponsor))
    response["Content-Security-Policy"] = EMAIL_PREVIEW_CSP
    return response
