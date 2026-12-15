from functools import cache

from django.conf import settings


@cache
def coverage() -> dict:
    """How many jurisdictions and states the scrapers cover, for the marketing copy."""
    from permits.sources import SOURCES, daily_sources, state_of

    names = {SOURCES[k].jurisdiction for k in daily_sources() if not getattr(SOURCES[k], "jurisdiction_field", None)}
    regional = sum(1 for k in daily_sources() if getattr(SOURCES[k], "jurisdiction_field", None))
    states = {state_of(n) for n in names} - {"", "DC"}
    from permits.metros import METROS

    return {
        "jurisdictions": len(names) + regional,
        "states": len(states),
        "dc": any(n.endswith(", DC") for n in names),
        "metros": len(METROS),
    }


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "PRO_ENABLED": settings.PRO_ENABLED,
        "PRICE_DISPLAY": settings.PRICE_DISPLAY,
        "PRICE_DISPLAY_ALL": settings.PRICE_DISPLAY_ALL if settings.STRIPE_PRICE_ID_ALL else "",
        "COVERAGE": coverage(),
        "FREE": {"areas": settings.FREE_MAX_AREAS, "targets": settings.FREE_MAX_TARGETS},
    }
