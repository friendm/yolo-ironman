import csv
from itertools import chain

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import StreamingHttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from records.exports import COLUMNS, recent, rows

from .digest import preference_from_token, send_welcome
from .forms import PreferenceForm
from .models import DigestPreference
from .plans import plan_for


@login_required
def preferences(request):
    pref, _ = DigestPreference.objects.get_or_create(user=request.user)
    plan = plan_for(request.user)
    form = PreferenceForm(request.POST or None, instance=pref, plan=plan)
    if request.method == "POST" and form.is_valid():
        first_area = not DigestPreference.objects.get(pk=pref.pk).jurisdictions
        form.save()
        if first_area and pref.jurisdictions and send_welcome(request.user):
            # They signed up without an area (Google, Microsoft): the welcome waited for one.
            messages.success(request, "Digest settings saved. We've emailed you the latest permits in your area.")
        else:
            messages.success(request, "Digest settings saved.")
        return redirect("account")
    from records.contractor_pages import contractor_url

    follows = [(c, contractor_url(c)) for c in pref.contractors.order_by("name")]
    return render(request, "digests/preferences.html", {"form": form, "plan": plan, "follows": follows})


# The signed token is the authorization; mail clients send RFC 8058 one-click POSTs without a CSRF token.
@csrf_exempt
def unsubscribe(request, token):
    pref = preference_from_token(token)
    if pref is None:
        return render(request, "digests/unsubscribe.html", {"invalid": True}, status=400)
    if request.method == "POST":
        pref.is_enabled = False
        pref.save(update_fields=["is_enabled"])
        return render(request, "digests/unsubscribe.html", {"done": True})
    # A GET only asks, so link scanners that open URLs don't unsubscribe anyone.
    return render(request, "digests/unsubscribe.html", {"email": pref.user.email})


@login_required
def export_csv(request):
    """Pro: the last 30 days of permits in the subscriber's areas and lead types, as CSV."""
    plan = plan_for(request.user)
    if not plan.paid:
        messages.info(request, "CSV export is part of Premium.")
        return redirect("billing:subscribe")
    pref, _ = DigestPreference.objects.get_or_create(user=request.user)
    if not pref.jurisdictions:
        messages.error(request, "Pick your areas first; the export covers them.")
        return redirect("digests:preferences")
    qs = recent(EXPORT_DAYS).filter(jurisdiction__in=plan.area_filter(pref.jurisdictions))
    buffer = _Echo()
    writer = csv.writer(buffer)
    lines = (writer.writerow(r) for r in chain([COLUMNS], rows(qs, pref.targets or ())))
    response = StreamingHttpResponse(lines, content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="permits-{timezone.localdate():%Y-%m-%d}.csv"'
    return response


EXPORT_DAYS = 30


class _Echo:
    """A file-like object whose write() returns the line, for streaming CSV."""

    def write(self, value):
        return value
