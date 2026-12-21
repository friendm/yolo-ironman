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


REDDIT_EVENTS_KEY = "reddit_events"


def reddit_enabled(request) -> bool:
    """The Reddit Ads pixel, off for the same visitors as Google's tag."""
    return bool(settings.REDDIT_PIXEL_ID) and not opted_out(request)


def reddit_event(request, name: str, value: float | None = None, conversion_id: str = "") -> None:
    """Report a conversion (SignUp, Purchase) to Reddit on the next page this visitor sees. Kept in the session,
    so it survives the redirects after a sign-up or a checkout; conversion_id lets Reddit drop repeats."""
    if not settings.REDDIT_PIXEL_ID:
        return
    event = {"name": name, "conversion_id": conversion_id}
    if value is not None:
        event.update(value=value, currency="USD")
    request.session[REDDIT_EVENTS_KEY] = [*request.session.get(REDDIT_EVENTS_KEY, []), event][-5:]


def ads(request):
    """Template context: ADS.gtm (Google Tag Manager), ADS.enabled / ADS.id (Google Ads), ADS.ga_id
    (Analytics, or ""), ADS.load (either of those two), ADS.reddit_id (the Reddit pixel, or "") and
    ADS.reddit_events (conversions to report on this page)."""
    ads_on, ga_on, reddit_on = enabled(request), analytics_enabled(request), reddit_enabled(request)
    session = getattr(request, "session", None)
    events = session.pop(REDDIT_EVENTS_KEY, []) if session is not None and REDDIT_EVENTS_KEY in session else []
    return {
        "ADS": {
            "gtm": not opted_out(request),
            "enabled": ads_on,
            "id": settings.GOOGLE_ADS_ID,
            "ga_id": settings.GOOGLE_ANALYTICS_ID if ga_on else "",
            "load": ads_on or ga_on,
            "reddit_id": settings.REDDIT_PIXEL_ID if reddit_on else "",
            "reddit_events": events if reddit_on else [],
        }
    }
