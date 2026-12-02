"""Stripe Checkout for sponsorships: a one-time payment per order, confirmed by the webhook."""

from __future__ import annotations

import logging

import stripe
from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone

from billing.stripe_sync import StripeNotConfigured, _plain

from .models import Sponsor
from .placement import report_url

log = logging.getLogger(__name__)


def _key() -> str:
    if not settings.STRIPE_SECRET_KEY:
        raise StripeNotConfigured("Set STRIPE_SECRET_KEY")
    return settings.STRIPE_SECRET_KEY


def checkout_url(sponsor: Sponsor) -> str:
    weeks = (sponsor.ends_on - sponsor.starts_on).days // 7 + 1
    session = _plain(
        stripe.checkout.Session.create(
            api_key=_key(),
            mode="payment",
            customer_email=sponsor.contact_email,
            client_reference_id=f"sponsor-{sponsor.pk}",
            metadata={"sponsor_id": str(sponsor.pk)},
            line_items=[
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": "usd",
                        "unit_amount": sponsor.price_cents,
                        "product_data": {
                            "name": f"{settings.SITE_NAME} sponsorship, {weeks} week{'s' if weeks != 1 else ''}",
                            "description": f"{sponsor.starts_on:%b %-d} to {sponsor.ends_on:%b %-d, %Y}",
                        },
                    },
                }
            ],
            success_url=settings.SITE_URL + reverse("sponsors:thanks") + "?session_id={CHECKOUT_SESSION_ID}",
            cancel_url=settings.SITE_URL + reverse("sponsors:advertise"),
        )
    )
    sponsor.stripe_session_id = session["id"]
    sponsor.save(update_fields=["stripe_session_id"])
    return session["url"]


def apply_session(session) -> Sponsor | None:
    """Mark the order paid if Stripe says so; tell the sponsor and the reviewer once."""
    session = _plain(session)
    if session.get("mode") != "payment" or session.get("payment_status") != "paid":
        return None
    sponsor = Sponsor.objects.filter(stripe_session_id=session.get("id")).first()
    if sponsor is None or sponsor.paid_at is not None:
        return sponsor
    sponsor.paid_at = timezone.now()
    sponsor.save(update_fields=["paid_at"])
    report = report_url(sponsor)
    send_mail(
        f"Your {settings.SITE_NAME} sponsorship",
        f"Thanks, {sponsor.company}. We've received your payment and will review your message within one business "
        f"day. It runs {sponsor.starts_on:%b %-d} to {sponsor.ends_on:%b %-d, %Y} once approved.\n\n"
        f"Your results page (bookmark it): {report}\n",
        None,
        [sponsor.contact_email],
    )
    if settings.SPONSOR_REVIEW_EMAIL:
        send_mail(
            f"New sponsorship to review: {sponsor.company}",
            f"{sponsor.headline}\n{sponsor.body}\n{sponsor.link_url}\n\nApprove it in the admin.",
            None,
            [settings.SPONSOR_REVIEW_EMAIL],
        )
    return sponsor


def sync_session(session_id: str) -> Sponsor | None:
    return apply_session(stripe.checkout.Session.retrieve(session_id, api_key=_key()))
