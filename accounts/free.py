"""The free plan's sign-up: email, area, lead types; then a confirmation link, which also signs the user in."""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import login
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from config.ratelimit import limit_posts
from digests.digest import send_welcome
from digests.models import DigestPreference
from marketing.attribution import save_to_user
from marketing.tracking import conversion

from .forms import FreeSignupForm
from .models import User

log = logging.getLogger(__name__)

CONFIRM_SALT = "accounts.confirm-email"
CONFIRM_MAX_AGE = 7 * 24 * 3600


def confirm_token(user: User) -> str:
    return signing.dumps({"u": user.pk, "e": user.email}, salt=CONFIRM_SALT)


def user_from_token(token: str) -> User | None:
    try:
        data = signing.loads(token, salt=CONFIRM_SALT, max_age=CONFIRM_MAX_AGE)
    except signing.BadSignature:
        return None
    user = User.objects.filter(pk=data.get("u"), is_active=True).first()
    return user if user and user.email == data.get("e") else None


def _send(user: User, subject: str, template: str, context: dict) -> None:
    """A plain-text and an HTML version of accounts/<template>.txt / .html."""
    context = {"SITE_NAME": settings.SITE_NAME, "SITE_URL": settings.SITE_URL,
               "MAILING_ADDRESS": settings.MAILING_ADDRESS, **context}  # fmt: skip
    msg = EmailMultiAlternatives(subject, render_to_string(f"accounts/{template}.txt", context), to=[user.email])
    msg.attach_alternative(render_to_string(f"accounts/{template}.html", context), "text/html")
    msg.send()


def send_confirmation(user: User) -> None:
    from permits.leads import TARGETS

    pref = DigestPreference.objects.filter(user=user).first()
    context = {
        "url": settings.SITE_URL + reverse("free_confirm", args=[confirm_token(user)]),
        "areas": list(pref.jurisdictions or []) if pref else [],
        "lead_types": [TARGETS[t][0] for t in (pref.targets or []) if t in TARGETS] if pref else [],
    }
    _send(user, f"Confirm your free {settings.SITE_NAME} digest", "confirm_email", context)


def send_already_registered(user: User) -> None:
    context = {
        "login_url": settings.SITE_URL + reverse("login"),
        "reset_url": settings.SITE_URL + reverse("password_reset"),
    }
    _send(user, f"Your {settings.SITE_NAME} account", "already_registered", context)


@limit_posts("free_signup")
def free_signup(request):
    if request.user.is_authenticated:
        return redirect("account")
    initial = {k: request.GET[k] for k in ("area",) if k in request.GET}
    if "target" in request.GET:
        initial["targets"] = request.GET.getlist("target")
    following = None
    if request.GET.get("follow", "").isdigit():
        from records.models import Contractor

        following = Contractor.objects.filter(pk=int(request.GET["follow"])).first()
        if following:
            initial["follow"] = following.pk
    # "Continue with Google / Microsoft" from this page keeps the area and lead types it was opened with.
    from .social import PREFILL_KEY

    request.session[PREFILL_KEY] = {"area": initial.get("area"), "targets": initial.get("targets", [])}
    form = FreeSignupForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User.objects.create_user(email=email)  # no password: they sign in from the email link
            save_to_user(request, user)
            pref = DigestPreference.objects.create(
                user=user,
                frequency=settings.FREE_FREQUENCY,
                jurisdictions=[form.cleaned_data["area"]],
                targets=form.cleaned_data["targets"],
            )
            if form.cleaned_data.get("follow"):
                from records.models import Contractor

                pref.contractors.add(*Contractor.objects.filter(pk=form.cleaned_data["follow"]))
            send = send_confirmation
        elif user.email_confirmed_at is None:
            send = send_confirmation
        else:
            send = send_already_registered
        try:
            send(user)
        except Exception:
            # The account is saved; submitting again resends. Logged, so Sentry reports it.
            log.exception("signup email to user %s failed", user.pk)
            form.add_error(
                None, "We couldn't send your confirmation email just now. Please try again in a few minutes."
            )
            return render(request, "accounts/free_signup.html", {"form": form, "following": following}, status=503)
        # The same answer whether or not the address already had an account.
        return render(request, "accounts/free_check_email.html", {"email": email})
    return render(request, "accounts/free_signup.html", {"form": form, "following": following})


def free_confirm(request, token):
    user = user_from_token(token)
    if user is None:
        return render(request, "accounts/free_confirmed.html", {"invalid": True}, status=400)
    newly = user.email_confirmed_at is None
    if newly:
        user.email_confirmed_at = timezone.now()
        user.save(update_fields=["email_confirmed_at"])
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    context = {"preference": getattr(user, "digest", None)}
    if newly:  # a signup counts once, not on every click of the link
        context["conversion"] = conversion("GOOGLE_ADS_SIGNUP_LABEL", transaction_id=f"signup-{user.pk}")
        context["welcome_sent"] = send_welcome(user)
    return render(request, "accounts/free_confirmed.html", context)
