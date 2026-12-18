from django import forms

from permits.leads import TARGETS

from .models import DigestPreference, jurisdiction_choices

# A digest covers one state; the one metro that crosses state lines can mix its states.
CROSS_STATE_METROS = {"washington"}


def one_state(areas) -> bool:
    """Whether these areas are all in one state, or all in a metro that crosses state lines (Washington, DC)."""
    from permits.metros import metro_of
    from permits.sources import state_of

    if len({state_of(a) for a in areas}) <= 1:
        return True
    metros = {metro_of(a) for a in areas}
    return len(metros) == 1 and metros <= CROSS_STATE_METROS


def target_choices() -> list[tuple[str, str]]:
    return [(key, f"{label} — {who}") for key, (label, who) in TARGETS.items()]


class PreferenceForm(forms.ModelForm):
    jurisdictions = forms.MultipleChoiceField(
        choices=(),
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Areas",
        help_text="Pick the cities and counties you cover, in one state.",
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
        choices = jurisdiction_choices()
        if plan is not None and plan.metro:
            # A one-metro plan picks areas in its metro; the account page changes the metro.
            from permits.metros import name

            choices = [(g, [a for a in areas if plan.covers(a[0])]) for g, areas in choices]
            choices = [(g, areas) for g, areas in choices if areas]
            self.fields[
                "jurisdictions"
            ].help_text = f"Your Pro plan covers the {name(plan.metro)} metro: pick any of its cities and counties."
        elif plan is not None and plan.paid:
            self.fields["jurisdictions"].help_text = (
                "Pick the cities and counties you cover, in one state. The Washington, DC metro can mix DC, "
                "Maryland and Virginia."
            )
        self.fields["jurisdictions"].choices = choices
        if plan is not None and not plan.paid:
            # The free plan's schedule is fixed; its limits are shown up front and checked below.
            del self.fields["frequency"]
            self.fields[
                "jurisdictions"
            ].help_text = f"Free plan: {plan.max_areas} area. Pro covers as many as you like."
            self.fields["targets"].required = True
            self.fields["targets"].error_messages["required"] = "Pick the kind of leads you want."
            if plan.max_targets:
                self.fields["targets"].help_text = f"Free plan: up to {plan.max_targets}. Pro covers every kind."

    def clean_jurisdictions(self):
        areas = self.cleaned_data["jurisdictions"]
        if self.plan and self.plan.max_areas and len(areas) > self.plan.max_areas:
            raise forms.ValidationError(f"The free plan covers {self.plan.max_areas} area. Upgrade to Pro for more.")
        if not one_state(areas):
            raise forms.ValidationError(
                "Pick areas in one state. (The Washington, DC metro can mix DC, Maryland and Virginia.)"
            )
        return areas

    def clean_targets(self):
        targets = self.cleaned_data["targets"]
        if self.plan and self.plan.max_targets and len(targets) > self.plan.max_targets:
            raise forms.ValidationError(
                f"The free plan covers up to {self.plan.max_targets} kinds of leads. Upgrade to Pro for all of them."
            )
        return targets

    class Meta:
        model = DigestPreference
        fields = ("is_enabled", "frequency", "jurisdictions", "targets", "keywords")
        labels = {"is_enabled": "Send me the digest"}
        widgets = {"frequency": forms.RadioSelect}
