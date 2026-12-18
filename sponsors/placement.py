"""Pick the sponsor for a free digest, and the signed links that count clicks."""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings
from django.core import signing
from django.urls import reverse
from django.utils import timezone

from .models import Sponsor, SponsorDay

CLICK_SALT = "sponsors.click"
REPORT_SALT = "sponsors.report"


def pick(areas, targets, day=None) -> Sponsor | None:
    """The running sponsor that fits these areas and lead types and has been shown least today."""
    day = day or timezone.localdate()
    fitting = [s for s in Sponsor.running(day) if s.fits(areas, targets)]
    if not fitting:
        return None
    shown = dict(SponsorDay.objects.filter(day=day, sponsor__in=fitting).values_list("sponsor_id", "impressions"))
    # Area- or lead-type-specific sponsors first (they paid for that audience), then the least shown.
    return min(fitting, key=lambda s: (not (s.areas or s.targets), shown.get(s.pk, 0), s.pk))


@dataclass(frozen=True)
class HouseAd:
    """Our own ad for TradesBio, shaped like a Sponsor for the digest's sponsor block."""

    url: str
    company: str = "TradesBio"
    headline: str = "Get a free page for your business"
    body: str = (
        "One link for your phone, reviews, license and insurance, with a QR code for your truck and yard signs. "
        "Free, set up in five minutes."
    )
    link_text: str = "Make your free page"
    image_url: str = ""


def house_ad(campaign: str = "digest") -> HouseAd | None:
    """Fills the sponsor slot when no paying sponsor fits; None when TRADESBIO_URL is turned off."""
    if not settings.TRADESBIO_URL:
        return None
    return HouseAd(f"{settings.TRADESBIO_URL}/?utm_source=newpulls&utm_medium=email&utm_campaign={campaign}")


def record_impression(sponsor: Sponsor, day=None) -> None:
    SponsorDay.bump(sponsor, day or timezone.localdate(), "impressions")


def click_url(sponsor: Sponsor) -> str:
    return settings.SITE_URL + reverse("sponsors:click", args=[signing.dumps(sponsor.pk, salt=CLICK_SALT)])


def report_url(sponsor: Sponsor) -> str:
    return settings.SITE_URL + reverse("sponsors:report", args=[signing.dumps(sponsor.pk, salt=REPORT_SALT)])


def sponsor_from(token: str, salt: str) -> Sponsor | None:
    try:
        pk = signing.loads(token, salt=salt)
    except signing.BadSignature:
        return None
    return Sponsor.objects.filter(pk=pk).first()
