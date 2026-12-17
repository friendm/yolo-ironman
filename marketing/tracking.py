"""Whether to load Google's tag (Ads and/or Analytics) for this request, and the conversions a page reports."""

from __future__ import annotations

from django.conf import settings

OPT_OUT_COOKIE = "ads_opt_out"


def opted_out(request) -> bool:
    """The visitor used our opt-out, or their browser sends Global Privacy Control."""
    return request.COOKIES.get(OPT_OUT_COOKIE) == "1" or request.headers.get("Sec-GPC") == "1"


def enabled(request) -> bool:
    return bool(settings.GOOGLE_ADS_ID) and not opted_out(request)


def conversion(label_setting: str, value: float | None = None, transaction_id: str = "") -> dict | None:
    """A conversion for a page to report, if that conversion's label is configured."""
    label = getattr(settings, label_setting, "")
    if not (settings.GOOGLE_ADS_ID and label):
        return None
    return {
        "send_to": f"{settings.GOOGLE_ADS_ID}/{label}",
        "value": value,
        "currency": "USD" if value is not None else "",
        "transaction_id": transaction_id,
    }


def analytics_enabled(request) -> bool:
    """Google Analytics, off for the same visitors as the ad tag: our opt-out and Global Privacy Control."""
    return bool(settings.GOOGLE_ANALYTICS_ID) and not opted_out(request)


def ads(request):
    """Template context: ADS.enabled / ADS.id (Google Ads), ADS.ga_id (Analytics, or ""), ADS.load (either)."""
    ads_on, ga_on = enabled(request), analytics_enabled(request)
    return {
        "ADS": {
            "enabled": ads_on,
            "id": settings.GOOGLE_ADS_ID,
            "ga_id": settings.GOOGLE_ANALYTICS_ID if ga_on else "",
            "load": ads_on or ga_on,
        }
    }
