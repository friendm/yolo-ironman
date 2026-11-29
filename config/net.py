"""The visitor's IP address, for lockouts and rate limits."""

from __future__ import annotations

from django.conf import settings


def client_ip(request) -> str:
    """Behind N trusted proxies, the Nth address from the right of X-Forwarded-For is the one the
    outermost proxy saw. Anything to its left was sent by the visitor and can be forged, so it's ignored."""
    count = settings.TRUSTED_PROXY_COUNT
    remote = request.META.get("REMOTE_ADDR", "")
    if count <= 0:
        return remote
    hops = [h.strip() for h in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if h.strip()]
    if len(hops) < count:
        return remote
    return hops[-count]
