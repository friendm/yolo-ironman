from django import forms
from django.conf import settings
from django.contrib.auth.forms import PasswordResetForm, UserCreationForm

from config.background import run_in_background
from digests.forms import target_choices
from digests.models import metro_area_choices

from .models import User


class FreeSignupForm(forms.Form):
    """The free plan: just an email address, an area and the kinds of leads wanted. No password, no card."""

    email = forms.EmailField(label="Work email")
    area = forms.ChoiceField(label="Your area", choices=())
    targets = forms.MultipleChoiceField(
        label="Leads you want",
        choices=(),
        widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "Pick the kind of leads you want."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["area"].choices = [("", "Choose a city or county")] + metro_area_choices()
        self.fields["targets"].choices = target_choices()
        self.fields["targets"].help_text = (
            f"Pick up to {settings.FREE_MAX_TARGETS} on the free plan."
            if settings.FREE_MAX_TARGETS
            else "Pick as many as you like."
        )

    follow = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_targets(self):
        targets = self.cleaned_data["targets"]
        if settings.FREE_MAX_TARGETS and len(targets) > settings.FREE_MAX_TARGETS:
            raise forms.ValidationError(
                f"The free plan covers up to {settings.FREE_MAX_TARGETS} kinds of leads. Premium covers them all."
            )
        return targets


class SignupForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("email", "company")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists. Try signing in.")
        return email


class ResetPasswordForm(PasswordResetForm):
    """Also send the link to accounts that never had a password (free sign-ups, Google/Microsoft sign-ins).

    Django skips those by default, so "Forgot your password?" silently sent them nothing. The link proves they
    own the inbox, the same proof the free sign-up and its sign-in links rely on.
    """

    def get_users(self, email):
        return (
            u
            for u in User._default_manager.filter(email__iexact=email, is_active=True)
            if u.email.casefold() == email.casefold()
        )

    def send_mail(self, subject_template_name, email_template_name, context, *args, **kwargs):
        context = {"SITE_NAME": settings.SITE_NAME, "SITE_URL": settings.SITE_URL,
                   "MAILING_ADDRESS": settings.MAILING_ADDRESS,
                   "link_days": max(1, settings.PASSWORD_RESET_TIMEOUT // 86400), **context}  # fmt: skip
        # After the response, so the "check your email" page doesn't wait on the email service.
        run_in_background(
            super().send_mail,
            subject_template_name,
            email_template_name,
            context,
            *args,
            label="password reset email",
            **kwargs,
        )
