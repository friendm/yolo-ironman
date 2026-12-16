"""The site's URLs plus views that fail on purpose, for the error page tests."""

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.urls import path

from config.urls import urlpatterns as site


def boom(request):
    raise RuntimeError("deliberate failure")


def forbidden(request):
    raise PermissionDenied


def suspicious(request):
    raise SuspiciousOperation("deliberately odd request")


urlpatterns = [
    path("test-boom/", boom),
    path("test-forbidden/", forbidden),
    path("test-suspicious/", suspicious),
    *site,
]
