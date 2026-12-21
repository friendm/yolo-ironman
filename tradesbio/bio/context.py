from django.conf import settings


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "GTM": request.headers.get("Sec-GPC") != "1",  # Google Tag Manager
        "GA_ID": analytics_id(request),
        "NEWPULLS_URL": settings.NEWPULLS_URL,
        "DOMAIN": {"url": settings.DOMAIN_AFFILIATE_URL, "name": settings.DOMAIN_AFFILIATE_NAME},
        "LEGAL": {"name": settings.LEGAL_NAME, "state": settings.LEGAL_STATE, "contact": settings.CONTACT_EMAIL},
    }


def analytics_id(request) -> str:
    """The Google Analytics ID to load, or "" when it's not set up or the browser sends Global Privacy Control."""
    if request.headers.get("Sec-GPC") == "1":
        return ""
    return settings.GOOGLE_ANALYTICS_ID
