from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render

from .tracking import OPT_OUT_COOKIE, opted_out


def privacy(request):
    return render(request, "marketing/privacy.html", {"contact": settings.PRIVACY_CONTACT_EMAIL})


def terms(request):
    return render(request, "marketing/terms.html")


def bot(request):
    """What NewPullsBot is: the page its User-Agent points to, for site operators."""
    from permits.http import BOT_NAME, MIN_DELAY

    return render(
        request,
        "marketing/bot.html",
        {"contact": settings.PRIVACY_CONTACT_EMAIL, "bot_name": BOT_NAME, "min_delay": MIN_DELAY},
    )


def opt_out(request):
    """'Do Not Sell or Share My Personal Information': stop loading ad tracking in this browser."""
    if request.method == "POST":
        response = redirect("marketing:opt_out")
        if request.POST.get("action") == "opt_in":
            response.delete_cookie(OPT_OUT_COOKIE)
            messages.success(request, "Ad measurement is back on in this browser.")
        else:
            response.set_cookie(
                OPT_OUT_COOKIE,
                "1",
                max_age=2 * 365 * 24 * 3600,
                secure=not settings.DEBUG,
                httponly=True,
                samesite="Lax",
            )
            messages.success(request, "Done. We won't load advertising tags in this browser.")
        return response
    return render(
        request,
        "marketing/opt_out.html",
        {"opted_out": opted_out(request), "gpc": request.headers.get("Sec-GPC") == "1"},
    )


# Where a Reddit ad sends people when it doesn't name an area (the ads run in Atlanta first).
LANDING_DEFAULT_AREA = "City of Atlanta, GA"
LANDING_ROWS = 5


def reddit(request):
    """The landing page for Reddit ads: what the digest is, real permits from the ad's area, and the free
    sign-up form, pre-filled from the ad's link (?area=…&target=…). The utm tags on the link are saved by
    AttributionMiddleware like on any page. Kept out of search results: it's for ad clicks."""
    from accounts.forms import FreeSignupForm
    from accounts.social import PREFILL_KEY
    from digests.models import metro_area_choices
    from permits.leads import TARGETS
    from records.public import WINDOW_DAYS, _split, area_summary, area_url

    offered = {value for _metro, options in metro_area_choices() for value, _label in options}
    area = request.GET.get("area", "")
    if area not in offered:
        area = LANDING_DEFAULT_AREA if LANDING_DEFAULT_AREA in offered else ""
    targets = [t for t in request.GET.getlist("target") if t in TARGETS]
    initial = {"area": area, "targets": targets}
    # "Continue with Google / Microsoft" keeps the area and lead types, as on the sign-up page.
    request.session[PREFILL_KEY] = {"area": area or None, "targets": targets}

    form = FreeSignupForm(initial=initial)
    # Short names here (the sign-up page also says who each type is for), so the form fits beside the copy.
    form.fields["targets"].choices = [(k, label) for k, (label, _who) in TARGETS.items()]

    rows, total, by_target = [], 0, []
    if area:
        summary = area_summary(area)
        focus = targets[0] if len(targets) == 1 else ""
        latest = summary["rows"].get(focus, [])
        # Permits with a named contractor first: they show what a lead looks like. Never a phone number or a
        # house number here (public page); those are in the emails.
        rows = sorted(latest, key=lambda r: not r["contractor"])[:LANDING_ROWS]
        total = summary["totals"].get(focus, 0)
        by_target = sorted(
            ((TARGETS[k][0], n) for k, n in summary["counts"].items() if k in TARGETS), key=lambda t: -t[1]
        )[:6]
    return render(
        request,
        "marketing/reddit.html",
        {
            "form": form,
            "area": area,
            "area_name": _split(area)[0] if area else "",
            "area_page": area_url(area) if area else "",
            "focus_label": TARGETS[targets[0]][0] if len(targets) == 1 else "",
            "rows": rows,
            "total": total,
            "by_target": by_target,
            "window_days": WINDOW_DAYS,
        },
    )
