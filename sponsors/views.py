from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.utils import timezone

from .models import SponsorDay
from .placement import CLICK_SALT, REPORT_SALT, sponsor_from


def click(request, token):
    """Count the click, then go to the sponsor's own link (never one taken from the request)."""
    sponsor = sponsor_from(token, CLICK_SALT)
    if sponsor is None:
        raise Http404("Unknown link")
    if request.method == "GET":
        SponsorDay.bump(sponsor, timezone.localdate(), "clicks")
    return HttpResponseRedirect(sponsor.link_url)


def report(request, token):
    """The sponsor's own results page; the signed link is the password."""
    sponsor = sponsor_from(token, REPORT_SALT)
    if sponsor is None:
        raise Http404("Unknown report")
    days = list(sponsor.days.all())
    totals = sponsor.totals()
    rate = (100 * totals["clicks"] / totals["impressions"]) if totals["impressions"] else 0
    return render(request, "sponsors/report.html", {"sponsor": sponsor, "days": days, "totals": totals, "rate": rate})
