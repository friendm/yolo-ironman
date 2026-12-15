from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.shortcuts import redirect, render

from config.ratelimit import limit_posts
from digests.models import DigestPreference
from marketing.attribution import save_to_user

from .forms import SignupForm


@limit_posts("signup")
def signup(request):
    if not settings.PRO_ENABLED:  # free-only: the paid sign-up is closed
        return redirect("free_signup")
    if request.user.is_authenticated:
        return redirect("account")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        save_to_user(request, user)
        DigestPreference.objects.create(user=user)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("billing:subscribe")
    return render(request, "accounts/signup.html", {"form": form})


@login_required
def account(request):
    from billing.forms import MetroForm
    from digests.plans import plan_for
    from marketing.referrals import share_url
    from permits.metros import name

    user = request.user
    plan = plan_for(user)
    return render(
        request,
        "accounts/account.html",
        {
            "subscription": getattr(user, "subscription", None),
            "preference": DigestPreference.objects.get_or_create(user=user)[0],
            "share_url": share_url(user),
            "referred": user.referrals.count(),
            "converted": user.referrals.exclude(referral_rewarded_at=None).count(),
            "plan": plan,
            "metro_name": name(plan.metro),
            "metro_form": MetroForm(initial={"metro": plan.metro}) if plan.metro else None,
        },
    )


@login_required
def set_password(request):
    """Free sign-ups have no password; this sets one (users who have one use the change-password page)."""
    if request.user.has_usable_password():
        return redirect("password_change")
    form = SetPasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        update_session_auth_hash(request, form.user)
        messages.success(request, "Password set. You can now sign in with your email and password.")
        return redirect("account")
    return render(request, "accounts/set_password.html", {"form": form})
