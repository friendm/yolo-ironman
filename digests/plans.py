"""What each plan gets. Paid: an active or trialing Stripe subscription. Everyone else is on the free plan."""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings


@dataclass(frozen=True)
class Plan:
    paid: bool
    frequency: str | None  # None: the subscriber's own choice
    max_areas: int | None
    max_targets: int | None
    max_permits: int | None
    contractor_contact: bool  # phone and license in the digest
    sponsors: bool


PAID = Plan(True, None, None, None, None, True, False)


def free_plan() -> Plan:
    return Plan(
        paid=False,
        frequency=settings.FREE_FREQUENCY,
        max_areas=settings.FREE_MAX_AREAS,
        max_targets=settings.FREE_MAX_TARGETS,
        max_permits=settings.FREE_MAX_PERMITS,
        contractor_contact=settings.FREE_SHOW_CONTRACTOR_CONTACT,
        sponsors=True,
    )


def plan_for(user) -> Plan:
    return PAID if user.has_active_subscription else free_plan()


def can_receive(user) -> bool:
    """Paying subscribers always; free users once they've confirmed their address."""
    return user.is_active and (user.has_active_subscription or user.email_confirmed_at is not None)
