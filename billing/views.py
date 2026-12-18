import logging

import stripe
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from permits import metros

from . import stripe_sync
from .forms import MetroForm, PlanForm
from .models import Subscription

log = logging.getLogger(__name__)

SUBSCRIPTION_EVENTS = {
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "customer.subscription.paused",
    "customer.subscription.resumed",
}


def _default_metro(user) -> str:
    if user.pro_metro in metros.METROS:
        return user.pro_metro
    pref = getattr(user, "digest", None)
    return metros.guess(pref.jurisdictions if pref else ()) or ""


def subscribe(request):
    from django.conf import settings

    if not settings.PRO_ENABLED:  # free-only: checkout is closed; existing subscribers manage billing as before
        return redirect("account" if request.user.is_authenticated else "free_signup")
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if request.user.has_active_subscription:
        return redirect("account")
    initial = {"metro": request.GET.get("metro") or _default_metro(request.user)}
    if request.GET.get("plan") == Subscription.ALL_METROS:
        initial["tier"] = Subscription.ALL_METROS
    form = PlanForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        tier, metro = form.cleaned_data["tier"], form.cleaned_data["metro"]
        if tier == Subscription.ALL_METROS:
            metro = ""
        user = request.user
        if user.pro_metro != metro:
            user.pro_metro = metro
            user.save(update_fields=["pro_metro"])
        try:
            return redirect(stripe_sync.create_checkout_session(user, tier, metro))
        except stripe_sync.StripeNotConfigured:
            log.error("Checkout attempted but Stripe is not configured")
            messages.error(request, "Payments aren't set up yet. Please try again later.")
        except stripe.StripeError:
            log.exception("Stripe checkout failed")
            messages.error(request, "We couldn't reach the payment provider. Please try again.")
    return render(request, "billing/subscribe.html", {"form": form, "metro_areas": metro_areas()})


def metro_areas() -> list[tuple[str, list[str]]]:
    """Each metro and the areas in it, for the checkout page."""
    from permits.sources import state_of

    def label(j: str) -> str:
        state = state_of(j)
        return j[: -len(state) - 2] if state and j.endswith(", " + state) else j

    listed = []
    for key, name in metros.choices():
        areas = [label(j) for j in metros.jurisdictions_in(key)]
        covers = metros.METROS[key].covers
        listed.append((name, areas if areas or not covers else [covers]))
    return listed


@login_required
@require_POST
def change_metro(request):
    """A one-metro subscriber moves their plan to another metro, at most once every METRO_CHANGE_DAYS.
    Areas outside the new metro come off their digest."""
    from datetime import timedelta

    from django.conf import settings
    from django.utils import timezone

    from digests.models import DigestPreference
    from digests.plans import plan_for

    user = request.user
    form = MetroForm(request.POST)
    plan = plan_for(user)
    if not form.is_valid() or not plan.paid:
        return redirect("account")
    if plan.metro is None:
        messages.info(request, "Your plan already covers every metro.")
        return redirect("account")
    metro = form.cleaned_data["metro"]
    if metro == user.pro_metro:
        return redirect("account")
    wait = timedelta(days=settings.METRO_CHANGE_DAYS)
    if user.pro_metro and user.pro_metro_changed_at and timezone.now() - user.pro_metro_changed_at < wait:
        next_change = timezone.localtime(user.pro_metro_changed_at + wait)
        messages.error(request, f"You can change your metro again on {next_change:%B %-d}.")
        return redirect("account")
    user.pro_metro, user.pro_metro_changed_at = metro, timezone.now()
    user.save(update_fields=["pro_metro", "pro_metro_changed_at"])
    pref = DigestPreference.objects.filter(user=user).first()
    if pref and pref.jurisdictions:
        kept = [j for j in pref.jurisdictions if metros.metro_of(j) == metro]
        if kept != pref.jurisdictions:
            pref.jurisdictions = kept
            pref.save(update_fields=["jurisdictions"])
    messages.success(request, f"Your Premium plan now covers {metros.name(metro)}. Pick your areas there.")
    return redirect("digests:preferences")


@login_required
def success(request):
    session_id = request.GET.get("session_id", "")
    if session_id:
        try:
            stripe_sync.sync_checkout_session(session_id, request.user)
        except (stripe.StripeError, stripe_sync.StripeNotConfigured):
            # The webhook will catch up; the page just says so.
            log.exception("Could not sync checkout session")
    sub = getattr(request.user, "subscription", None)
    context = {"subscription": sub}
    if sub and sub.is_active and session_id:
        from django.conf import settings

        from marketing.tracking import conversion, reddit_event

        value = settings.PRO_ALL_CONVERSION_VALUE if sub.tier == sub.ALL_METROS else settings.PRO_CONVERSION_VALUE
        context["conversion"] = conversion("GOOGLE_ADS_PRO_LABEL", value=value, transaction_id=session_id)
        reddit_event(request, "Purchase", value=value, conversion_id=session_id)
    return render(request, "billing/success.html", context)


@login_required
@require_POST
def portal(request):
    sub = Subscription.objects.filter(user=request.user).first()
    if not sub:
        return redirect("billing:subscribe")
    try:
        return redirect(stripe_sync.create_portal_session(sub))
    except (stripe.StripeError, stripe_sync.StripeNotConfigured):
        log.exception("Stripe billing portal failed")
        messages.error(request, "We couldn't open billing right now. Please try again.")
        return redirect("account")


@csrf_exempt
@require_POST
def webhook(request):
    try:
        event = stripe_sync.construct_event(request.body, request.headers.get("Stripe-Signature", ""))
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponseBadRequest("invalid signature")
    except stripe_sync.StripeNotConfigured:
        log.error("Stripe webhook received but STRIPE_WEBHOOK_SECRET is not set")
        return HttpResponse(status=500)

    obj = event["data"]["object"]
    kind = event["type"]
    if kind == "checkout.session.completed" and obj.get("mode") == "subscription" and obj.get("subscription"):
        stripe_sync.refresh_subscription(obj["subscription"])
    elif (
        kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded")
        and obj.get("mode") == "payment"
    ):
        from sponsors.payments import sync_session

        sync_session(obj["id"])  # re-read from Stripe rather than trust the payload
    elif kind in SUBSCRIPTION_EVENTS:
        stripe_sync.refresh_subscription(obj["id"])
    return HttpResponse(status=200)
