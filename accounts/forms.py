from django import forms
from django.conf import settings
from django.contrib.auth.forms import UserCreationForm

from digests.forms import target_choices
from digests.models import jurisdiction_choices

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
        self.fields["area"].choices = [("", "Choose a city or county")] + jurisdiction_choices()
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
                f"The free plan covers up to {settings.FREE_MAX_TARGETS} kinds of leads. Pro covers them all."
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
