"""Calls to Stripe, kept in one place so views and tests have a single seam."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import stripe
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .models import Subscription

log = logging.getLogger(__name__)


class StripeNotConfigured(RuntimeError):
    pass


def _plain(obj) -> dict:
    """Stripe objects are not dicts (stripe-python 13+); work with plain dicts everywhere."""
    return obj.to_dict() if hasattr(obj, "to_dict") else obj


def _key() -> str:
    if not settings.STRIPE_SECRET_KEY or not settings.STRIPE_PRICE_ID:
        raise StripeNotConfigured("Set STRIPE_SECRET_KEY and STRIPE_PRICE_ID")
    return settings.STRIPE_SECRET_KEY


def get_or_create_customer(user) -> Subscription:
    sub = Subscription.objects.filter(user=user).first()
    if sub:
        return sub
    customer = _plain(stripe.Customer.create(api_key=_key(), email=user.email, metadata={"user_id": str(user.pk)}))
    return Subscription.objects.create(user=user, stripe_customer_id=customer["id"])


def price_for(tier: str) -> str:
    if tier == Subscription.ALL_METROS:
        if not settings.STRIPE_PRICE_ID_ALL:
            raise StripeNotConfigured("Set STRIPE_PRICE_ID_ALL")
        return settings.STRIPE_PRICE_ID_ALL
    return settings.STRIPE_PRICE_ID


def tier_of(stripe_sub) -> str:
    items = (stripe_sub.get("items") or {}).get("data") or []
    prices = {(item.get("price") or {}).get("id") for item in items}
    if settings.STRIPE_PRICE_ID_ALL and settings.STRIPE_PRICE_ID_ALL in prices:
        return Subscription.ALL_METROS
    return Subscription.ONE_METRO


def create_checkout_session(user, tier: str = Subscription.ONE_METRO, metro: str = "") -> str:
    """Start a Stripe Checkout session for the subscription and return its URL. The metro is kept on
    the user (it's ours, not billing's) and in the subscription's metadata for reference."""
    sub = get_or_create_customer(user)
    price = price_for(tier)
    session = _plain(
        stripe.checkout.Session.create(
            api_key=_key(),
            mode="subscription",
            customer=sub.stripe_customer_id,
            client_reference_id=str(user.pk),
            line_items=[{"price": price, "quantity": 1}],
            subscription_data={"metadata": {"tier": tier, "metro": metro}},
            success_url=settings.SITE_URL + reverse("billing:success") + "?session_id={CHECKOUT_SESSION_ID}",
            cancel_url=settings.SITE_URL + reverse("billing:subscribe"),
            allow_promotion_codes=True,
        )
    )
    return session["url"]


def create_portal_session(sub: Subscription) -> str:
    session = _plain(
        stripe.billing_portal.Session.create(
            api_key=_key(), customer=sub.stripe_customer_id, return_url=settings.SITE_URL + reverse("account")
        )
    )
    return session["url"]


def _period_end(stripe_sub) -> datetime | None:
    # Newer API versions keep the period on each subscription item; older ones on the subscription.
    ts = stripe_sub.get("current_period_end")
    if ts is None:
        items = (stripe_sub.get("items") or {}).get("data") or []
        ts = items[0].get("current_period_end") if items else None
    return datetime.fromtimestamp(ts, UTC) if ts else None


def apply_subscription(stripe_sub) -> Subscription | None:
    """Copy a Stripe subscription object's state onto our Subscription row."""
    stripe_sub = _plain(stripe_sub)
    customer = stripe_sub["customer"]
    customer_id = customer if isinstance(customer, str) else customer["id"]
    sub = Subscription.objects.filter(stripe_customer_id=customer_id).first()
    if not sub:
        log.warning("Stripe subscription %s for unknown customer %s", stripe_sub["id"], customer_id)
        return None
    sub.stripe_subscription_id = stripe_sub["id"]
    sub.status = stripe_sub["status"]
    sub.current_period_end = _period_end(stripe_sub)
    sub.cancel_at_period_end = bool(stripe_sub.get("cancel_at_period_end"))
    sub.tier = tier_of(stripe_sub)  # switching price in the billing portal changes the plan
    sub.save()
    if sub.is_active and sub.started_at is None:
        sub.started_at = timezone.now()
        sub.save(update_fields=["started_at"])
        from marketing.referrals import reward_for

        reward_for(sub.user)  # first time this subscription is active: thank whoever referred them
    if sub.is_active and sub.user.email_confirmed_at is None:
        # A paid subscription vouches for the address: if it lapses, the free digest keeps going.
        sub.user.email_confirmed_at = timezone.now()
        sub.user.save(update_fields=["email_confirmed_at"])
    return sub


def refresh_subscription(subscription_id: str) -> Subscription | None:
    """Fetch the subscription's current state from Stripe and store it.

    Webhook events can arrive late or out of order, so handlers re-read Stripe rather than trusting
    the event payload."""
    return apply_subscription(stripe.Subscription.retrieve(subscription_id, api_key=_key()))


def sync_checkout_session(session_id: str, user) -> Subscription | None:
    session = _plain(stripe.checkout.Session.retrieve(session_id, api_key=_key()))
    sub = Subscription.objects.filter(user=user).first()
    if not sub or session.get("customer") != sub.stripe_customer_id or not session.get("subscription"):
        return sub
    return refresh_subscription(session["subscription"])


def construct_event(payload: bytes, signature: str):
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise StripeNotConfigured("Set STRIPE_WEBHOOK_SECRET")
    return _plain(stripe.Webhook.construct_event(payload, signature, settings.STRIPE_WEBHOOK_SECRET))
