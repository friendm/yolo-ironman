import logging

import stripe
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import stripe_sync
from .models import Subscription

log = logging.getLogger(__name__)

SUBSCRIPTION_EVENTS = {
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "customer.subscription.paused",
    "customer.subscription.resumed",
}


@login_required
def subscribe(request):
    if request.user.has_active_subscription:
        return redirect("account")
    if request.method == "POST":
        try:
            return redirect(stripe_sync.create_checkout_session(request.user))
        except stripe_sync.StripeNotConfigured:
            log.error("Checkout attempted but Stripe is not configured")
            messages.error(request, "Payments aren't set up yet. Please try again later.")
        except stripe.StripeError:
            log.exception("Stripe checkout failed")
            messages.error(request, "We couldn't reach the payment provider. Please try again.")
    return render(request, "billing/subscribe.html")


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

        from marketing.tracking import conversion

        context["conversion"] = conversion(
            "GOOGLE_ADS_PRO_LABEL", value=settings.PRO_CONVERSION_VALUE, transaction_id=session_id
        )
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
