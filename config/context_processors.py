from django.conf import settings


def site(request):
    return {"SITE_NAME": settings.SITE_NAME, "PRICE_DISPLAY": settings.PRICE_DISPLAY}
