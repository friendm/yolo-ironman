from django import forms
from django.conf import settings

from permits import metros

from .models import Subscription


class PlanForm(forms.Form):
    """The Pro checkout page: one metro (and which) or, when that price is set up, every metro."""

    tier = forms.ChoiceField(widget=forms.RadioSelect, initial=Subscription.ONE_METRO, label="Plan")
    metro = forms.ChoiceField(required=False, label="Your metro")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["metro"].choices = [("", "Choose a metro…"), *metros.choices()]
        tiers = [(Subscription.ONE_METRO, f"One metro — {settings.PRICE_DISPLAY}")]
        if settings.STRIPE_PRICE_ID_ALL:
            tiers.append((Subscription.ALL_METROS, f"Every metro — {settings.PRICE_DISPLAY_ALL}"))
        self.fields["tier"].choices = tiers

    def clean(self):
        data = super().clean()
        if data.get("tier") == Subscription.ONE_METRO and not data.get("metro"):
            self.add_error("metro", "Choose the metro you cover.")
        return data


class MetroForm(forms.Form):
    metro = forms.ChoiceField(label="Metro")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["metro"].choices = metros.choices()
