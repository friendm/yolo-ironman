from django import forms

from permits.leads import TARGETS

from .models import DigestPreference, jurisdiction_choices


def target_choices() -> list[tuple[str, str]]:
    return [(key, f"{label} — {who}") for key, (label, who) in TARGETS.items()]


class PreferenceForm(forms.ModelForm):
    jurisdictions = forms.MultipleChoiceField(
        choices=(),
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Areas",
        help_text="Pick the cities and counties you cover.",
        error_messages={"required": "Pick at least one area."},
    )

    targets = forms.MultipleChoiceField(
        choices=target_choices,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Leads I want",
        help_text="Pick the kinds of work you sell to. Leave all unchecked to get every permit.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["jurisdictions"].choices = jurisdiction_choices()

    class Meta:
        model = DigestPreference
        fields = ("is_enabled", "frequency", "jurisdictions", "targets", "keywords")
        labels = {"is_enabled": "Send me the digest"}
        widgets = {"frequency": forms.RadioSelect}
