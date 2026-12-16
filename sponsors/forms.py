from __future__ import annotations

from datetime import timedelta

from django import forms
from django.conf import settings
from django.core.validators import URLValidator
from django.db.models import Q
from django.utils import timezone

from digests.forms import target_choices
from digests.models import jurisdiction_choices

from . import images
from .models import Sponsor


def next_monday():
    today = timezone.localdate()
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7)


class OrderForm(forms.ModelForm):
    area = forms.ChoiceField(label="Area", choices=(), required=False, help_text="Leave blank for every area.")
    targets = forms.MultipleChoiceField(
        label="Lead types",
        choices=(),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        help_text="Your message goes to subscribers who want these leads. Leave blank for all.",
    )
    weeks = forms.IntegerField(min_value=1, initial=4)
    # A text box, not type="url": browsers reject "mycompany.com" without https://, which the server adds itself.
    link_url = forms.URLField(
        label="Link",
        max_length=500,
        assume_scheme="https",
        validators=[URLValidator(schemes=["http", "https"])],
        widget=forms.TextInput(attrs={"inputmode": "url", "autocomplete": "url", "placeholder": "yourcompany.com"}),
        help_text="Your website or a landing page, e.g. yourcompany.com/offer.",
    )
    image = forms.ImageField(
        label="Logo or photo (optional)",
        required=False,
        help_text="JPEG, PNG or WebP, up to 5 MB. Square works best; it's shown small beside your message.",
    )

    class Meta:
        model = Sponsor
        fields = ("company", "contact_email", "headline", "body", "link_url", "link_text", "starts_on")
        labels = {"contact_email": "Your email", "link_url": "Link", "link_text": "Link text", "starts_on": "Start"}
        widgets = {
            "starts_on": forms.DateInput(attrs={"type": "date"}),
            "body": forms.Textarea(attrs={"rows": 3}),
        }

    field_order = ["company", "contact_email", "headline", "body", "image", "link_url", "link_text"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["area"].choices = [("", "Every area")] + jurisdiction_choices()
        self.fields["targets"].choices = target_choices()
        self.fields["weeks"].help_text = f"1 to {settings.SPONSOR_MAX_WEEKS} weeks."
        self.fields["starts_on"].initial = next_monday()
        if images.enabled():
            self.fields["image"].widget.attrs["accept"] = images.ACCEPT
        else:  # no durable storage configured: text-only ads
            del self.fields["image"]

    def clean_image(self):
        upload = self.cleaned_data.get("image")
        return images.clean(upload) if upload else None

    def clean_weeks(self):
        weeks = self.cleaned_data["weeks"]
        if weeks > settings.SPONSOR_MAX_WEEKS:
            raise forms.ValidationError(f"Book up to {settings.SPONSOR_MAX_WEEKS} weeks at a time.")
        return weeks

    def clean_starts_on(self):
        start = self.cleaned_data["starts_on"]
        if start < timezone.localdate():
            raise forms.ValidationError("Pick a start date from today on.")
        return start

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        start = data["starts_on"]
        end = start + timedelta(weeks=data["weeks"]) - timedelta(days=1)
        areas = [data["area"]] if data.get("area") else []
        targets = data.get("targets") or []
        # Approved sponsors (paid or added by hand) and paid orders still in review hold their slots.
        booked = Q(status=Sponsor.APPROVED) | Q(status=Sponsor.PENDING, paid_at__isnull=False)
        overlapping = Sponsor.objects.filter(booked, starts_on__lte=end, ends_on__gte=start)
        # A slot is an area and lead type; sponsors without either compete everywhere.
        clashes = [
            s
            for s in overlapping
            if (not s.areas or not areas or set(s.areas) & set(areas))
            and (not s.targets or not targets or set(s.targets) & set(targets))
        ]
        if len(clashes) >= settings.SPONSOR_MAX_PER_SLOT:
            raise forms.ValidationError(
                "That area and lead type is fully booked for those dates. Try a later start, another area or "
                "other lead types."
            )
        data["ends_on"], data["areas"], data["targets"] = end, areas, targets
        return data

    def save(self, commit=True):
        sponsor = super().save(commit=False)
        sponsor.ends_on = self.cleaned_data["ends_on"]
        sponsor.areas = self.cleaned_data["areas"]
        sponsor.targets = self.cleaned_data["targets"]
        sponsor.price_cents = self.cleaned_data["weeks"] * settings.SPONSOR_WEEKLY_PRICE_CENTS
        sponsor.status = Sponsor.PENDING
        if self.cleaned_data.get("image"):
            sponsor.image = self.cleaned_data["image"]
        if commit:
            sponsor.save()
        return sponsor
