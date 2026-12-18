"""'Continue with Google / Microsoft': how a social sign-in finds or creates a New Pulls account.

- Google says whether it verified the email. A verified address signs in to the account that has it (and confirms
  that account's email). For a confirmed account the password is kept; for an unconfirmed one allauth wipes it,
  since whoever set it never proved they own the address.
- Microsoft's address is not verified (work accounts can set any address), so it never signs in to an existing
  account. If the address is taken, the person is asked to sign in the usual way instead.
- A new account gets a digest preference (prefilled from the free sign-up page it came from, if any), the
  visit's ad attribution and referrer, and our confirmation email unless the provider verified the address."""

from __future__ import annotations

from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialApp
from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

PREFILL_KEY = "social_prefill"


def enabled_providers() -> list[tuple[str, str]]:
    names = {"google": "Google", "microsoft": "Microsoft"}
    return [(p, names[p]) for p in ("google", "microsoft") if p in settings.SOCIAL_APPS]


def _verified(sociallogin) -> set[str]:
    return {e.email.lower() for e in sociallogin.email_addresses if e.verified}


def _email(sociallogin) -> str:
    return (sociallogin.user.email or "").strip().lower()


class SocialAdapter(DefaultSocialAccountAdapter):
    def get_provider(self, request, provider, client_id=None):
        try:
            return super().get_provider(request, provider, client_id=client_id)
        except SocialApp.DoesNotExist:  # its client ID isn't set: a 404, not a server error
            raise Http404("sign-in provider not configured") from None

    def authenticate_by_email(self, sociallogin):
        found = super().authenticate_by_email(sociallogin)  # only provider-verified addresses
        if found:
            user, email = found
            if user.email_confirmed_at is not None:
                # Already proven theirs: record it so allauth keeps the account's password.
                EmailAddress.objects.update_or_create(
                    user=user, email__iexact=email, defaults={"email": email, "verified": True, "primary": True}
                )
            else:
                user.email_confirmed_at = timezone.now()
                user.save(update_fields=["email_confirmed_at"])
        return found

    def pre_social_login(self, request, sociallogin):
        if sociallogin.is_existing or request.user.is_authenticated:
            return
        email = _email(sociallogin)
        if not email:
            messages.error(request, "That account didn't share an email address, so we can't sign you in with it.")
            raise ImmediateHttpResponse(redirect("login"))
        if email not in _verified(sociallogin) and User.objects.filter(email__iexact=email).exists():
            messages.error(
                request,
                f"There's already an account for {email}. Sign in with your password or a reset link; "
                "Microsoft sign-in can't be matched to it automatically.",
            )
            raise ImmediateHttpResponse(redirect("login"))

    def is_open_for_signup(self, request, sociallogin):
        return True

    def save_user(self, request, sociallogin, form=None):
        from digests.digest import send_welcome
        from digests.models import DigestPreference
        from marketing.attribution import save_to_user

        from .free import send_confirmation

        user = super().save_user(request, sociallogin, form)
        user.email = user.email.lower()
        if user.has_usable_password():
            user.set_unusable_password()
        verified = _email(sociallogin) in _verified(sociallogin)
        if verified:
            user.email_confirmed_at = timezone.now()
        user.save()
        save_to_user(request, user)
        prefill = request.session.pop(PREFILL_KEY, None) or {}
        DigestPreference.objects.get_or_create(
            user=user,
            defaults={
                "frequency": settings.FREE_FREQUENCY,
                "jurisdictions": [prefill["area"]] if prefill.get("area") else [],
                "targets": list(prefill.get("targets") or [])[: settings.FREE_MAX_TARGETS or None],
            },
        )
        if verified:
            send_welcome(user)
            # A sign-up straight away (Google or Microsoft verified the address): Reddit sees it on the next page.
            from marketing.tracking import reddit_event

            reddit_event(request, "SignUp", conversion_id=f"signup-{user.pk}")
        else:
            send_confirmation(user)
        return user

    def get_connect_redirect_url(self, request, socialaccount):
        return reverse("account")

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        user.email = (user.email or "").strip().lower()
        return user
