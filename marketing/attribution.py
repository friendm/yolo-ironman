"""Remember where a visitor came from (first touch) and copy it onto their account when they sign up."""

from __future__ import annotations

from django.utils import timezone

CLICK_IDS = ("gclid", "gbraid", "wbraid")  # Google Ads click IDs (web, iOS app-to-web, web-to-app)
UTM = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content")
SESSION_KEY = "attribution"
MAX_LEN = 200


def from_request(request) -> dict:
    data = {}
    for key in (*CLICK_IDS, *UTM):
        value = request.GET.get(key, "").strip()
        if value:
            data[key] = value[:MAX_LEN]
    if any(k in data for k in CLICK_IDS):
        data["click_at"] = timezone.now().isoformat()
    if data:
        data["landing"] = request.path[:MAX_LEN]
    return data


class AttributionMiddleware:
    """On a GET with a click ID or utm tags, keep them in the session unless an earlier visit already did
    (first touch wins, except that an ad click replaces tags without one, so paid clicks get credit)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "GET" and request.GET:
            data = from_request(request)
            if data:
                current = request.session.get(SESSION_KEY) or {}
                has_click = any(k in current for k in CLICK_IDS)
                if not current or (not has_click and any(k in data for k in CLICK_IDS)):
                    request.session[SESSION_KEY] = data
        return self.get_response(request)


def save_to_user(request, user) -> None:
    """Copy the session's attribution onto a new account (once; later sign-ins don't overwrite it)."""
    data = request.session.get(SESSION_KEY) if hasattr(request, "session") else None
    if data and not user.attribution:
        user.attribution = dict(data)
        user.save(update_fields=["attribution"])
