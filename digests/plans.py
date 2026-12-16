"""What each plan gets. Paid: an active or trialing Stripe subscription (or Pro time from referrals), for one
metro or all of them. Everyone else is on the free plan."""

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
    max_follows: int | None = None  # contractors followed
    metro: str | None = None  # Pro for one metro (a permits.metros key); None: every metro

    def covers(self, jurisdiction: str) -> bool:
        if self.metro is None:
            return True
        from permits.metros import metro_of

        return metro_of(jurisdiction) == self.metro

    def area_filter(self, jurisdictions) -> list[str]:
        return [j for j in jurisdictions if self.covers(j)]


PAID = Plan(True, None, None, None, None, True, False)


def paid_plan(metro: str | None) -> Plan:
    return Plan(True, None, None, None, None, True, False, metro=metro)


def free_plan() -> Plan:
    return Plan(
        paid=False,
        frequency=settings.FREE_FREQUENCY,
        max_areas=settings.FREE_MAX_AREAS,
        max_targets=settings.FREE_MAX_TARGETS or None,  # 0: every lead type
        max_permits=settings.FREE_MAX_PERMITS,
        contractor_contact=settings.FREE_SHOW_CONTRACTOR_CONTACT,
        sponsors=True,
        max_follows=settings.FREE_MAX_FOLLOWS,
    )


def plan_for(user) -> Plan:
    """Pro is sold per metro: the metro the subscriber chose at checkout. The all-metros price covers
    every metro, and so does Pro with no metro chosen (subscribers from before per-metro pricing)."""
    if not user.has_pro:
        return free_plan()
    sub = getattr(user, "subscription", None)
    if sub is not None and sub.is_active and sub.tier == sub.ALL_METROS:
        return PAID
    from permits.metros import METROS

    return paid_plan(user.pro_metro if user.pro_metro in METROS else None)


def can_receive(user) -> bool:
    """Paying subscribers always; free users once they've confirmed their address."""
    return user.is_active and (user.has_pro or user.email_confirmed_at is not None)
