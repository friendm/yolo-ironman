from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt

from .digest import preference_from_token
from .forms import PreferenceForm
from .models import DigestPreference
from .plans import plan_for


@login_required
def preferences(request):
    pref, _ = DigestPreference.objects.get_or_create(user=request.user)
    plan = plan_for(request.user)
    form = PreferenceForm(request.POST or None, instance=pref, plan=plan)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Digest settings saved.")
        return redirect("account")
    return render(request, "digests/preferences.html", {"form": form, "plan": plan})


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
