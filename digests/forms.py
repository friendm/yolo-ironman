from django import forms

from permits.leads import TARGETS

from .models import DigestPreference, metro_area_choices


def one_metro(areas) -> bool:
    """Whether these areas are all in one metro area (a subscriber's digest covers one metro)."""
    from permits.metros import metro_of

    return len({metro_of(a) or a for a in areas}) <= 1


def target_choices() -> list[tuple[str, str]]:
    return [(key, f"{label} — {who}") for key, (label, who) in TARGETS.items()]


class PreferenceForm(forms.ModelForm):
    jurisdictions = forms.MultipleChoiceField(
        choices=(),
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Areas",
        help_text="Pick the cities and counties you cover, in one metro area.",
        error_messages={"required": "Pick at least one area."},
    )

    targets = forms.MultipleChoiceField(
        choices=target_choices,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Leads I want",
        help_text="Pick the kinds of work you sell to. Leave all unchecked to get every permit.",
    )

    def __init__(self, *args, plan=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.plan = plan
        choices = metro_area_choices()
        if plan is not None and plan.metro:
            # A one-metro plan picks areas in its metro; the account page changes the metro.
            from permits.metros import name

            choices = [(g, [a for a in areas if plan.covers(a[0])]) for g, areas in choices]
            choices = [(g, areas) for g, areas in choices if areas]
            self.fields[
                "jurisdictions"
            ].help_text = f"Your Premium plan covers the {name(plan.metro)} metro: pick any of its cities and counties."
        elif plan is not None and plan.paid:
            self.fields["jurisdictions"].help_text = "Pick the cities and counties you cover, in one metro area."
        self.fields["jurisdictions"].choices = choices
        if plan is not None and not plan.paid:
            # The free plan's schedule is fixed; its limits are shown up front and checked below.
            del self.fields["frequency"]
            self.fields[
                "jurisdictions"
            ].help_text = f"Free plan: {plan.max_areas} area. Premium covers as many as you like."
            self.fields["targets"].required = True
            self.fields["targets"].error_messages["required"] = "Pick the kind of leads you want."
            if plan.max_targets:
                self.fields["targets"].help_text = f"Free plan: up to {plan.max_targets}. Premium covers every kind."

    def clean_jurisdictions(self):
        areas = self.cleaned_data["jurisdictions"]
        if self.plan and self.plan.max_areas and len(areas) > self.plan.max_areas:
            raise forms.ValidationError(
                f"The free plan covers {self.plan.max_areas} area. Upgrade to Premium for more."
            )
        if not one_metro(areas):
            raise forms.ValidationError("Pick areas in one metro area.")
        return areas

    def clean_targets(self):
        targets = self.cleaned_data["targets"]
        if self.plan and self.plan.max_targets and len(targets) > self.plan.max_targets:
            raise forms.ValidationError(
                f"The free plan covers up to {self.plan.max_targets} kinds of leads. "
                "Upgrade to Premium for all of them."
            )
        return targets

    class Meta:
        model = DigestPreference
        fields = ("is_enabled", "frequency", "jurisdictions", "targets", "keywords")
        labels = {"is_enabled": "Send me the digest"}
        widgets = {"frequency": forms.RadioSelect}
