from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from config.ratelimit import limit_posts
from digests.models import DigestPreference

from .forms import SignupForm


@limit_posts("signup")
def signup(request):
    if request.user.is_authenticated:
        return redirect("account")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        DigestPreference.objects.create(user=user)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("billing:subscribe")
    return render(request, "accounts/signup.html", {"form": form})


@login_required
def account(request):
    return render(
        request,
        "accounts/account.html",
        {
            "subscription": getattr(request.user, "subscription", None),
            "preference": DigestPreference.objects.get_or_create(user=request.user)[0],
        },
    )
