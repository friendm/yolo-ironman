from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render

from .tracking import OPT_OUT_COOKIE, opted_out


def privacy(request):
    return render(request, "marketing/privacy.html", {"contact": settings.PRIVACY_CONTACT_EMAIL})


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
