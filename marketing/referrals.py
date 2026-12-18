"""Referral rewards: a month of Pro for the referrer when someone they referred first subscribes."""

from __future__ import annotations

import logging
from datetime import timedelta

import stripe
from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone

log = logging.getLogger(__name__)


def share_url(user, path: str = "/free/") -> str:
    return f"{settings.SITE_URL}{path}?ref={user.get_referral_code()}"


def reward_for(user) -> str | None:
    """Reward whoever referred `user`, once. Returns "credit", "pro_time" or None."""
    referrer = user.referred_by
    if referrer is None or user.referral_rewarded_at is not None or not referrer.is_active:
        return None
    kind = None
    sub = getattr(referrer, "subscription", None)
    if sub is not None and sub.is_active and settings.STRIPE_SECRET_KEY:
        try:
            stripe.Customer.create_balance_transaction(
                sub.stripe_customer_id,
                amount=-settings.REFERRAL_CREDIT_CENTS,
                currency="usd",
                description=f"Referral credit: {user.email} subscribed",
                api_key=settings.STRIPE_SECRET_KEY,
            )
            kind = "credit"
        except stripe.StripeError:
            log.exception("Referral credit for user %s failed; giving Pro time instead", referrer.pk)
    if kind is None:
        start = max(timezone.now(), referrer.pro_until or timezone.now())
        referrer.pro_until = start + timedelta(days=settings.REFERRAL_PRO_DAYS)
        fields = ["pro_until"]
        if not referrer.pro_metro:  # Pro earned this way is one-metro Pro: the metro of their areas
            from permits.metros import guess

            pref = getattr(referrer, "digest", None)
            referrer.pro_metro = guess(pref.jurisdictions if pref else ()) or ""
            fields.append("pro_metro")
        referrer.save(update_fields=fields)
        kind = "pro_time"
    user.referral_rewarded_at = timezone.now()
    user.save(update_fields=["referral_rewarded_at"])
    what = (
        f"${settings.REFERRAL_CREDIT_CENTS / 100:.0f} of credit on your next invoice"
        if kind == "credit"
        else f"Premium until {timezone.localtime(referrer.pro_until):%B %-d, %Y}"
    )
    send_mail(
        f"You earned a free month of {settings.SITE_NAME} Premium",
        f"Someone you referred just subscribed to Premium. Thank you! You've got {what}.\n\n"
        f"Keep sharing your link: {share_url(referrer)}\n"
        f"Your account: {settings.SITE_URL}{reverse('account')}\n",
        None,
        [referrer.email],
    )
    return kind
