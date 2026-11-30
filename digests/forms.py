from django import forms

from .models import DigestPreference, jurisdiction_choices


class PreferenceForm(forms.ModelForm):
    jurisdictions = forms.MultipleChoiceField(
        choices=(),
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Areas",
        help_text="Pick the cities and counties you cover.",
        error_messages={"required": "Pick at least one area."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["jurisdictions"].choices = jurisdiction_choices()

    class Meta:
        model = DigestPreference
        fields = ("is_enabled", "frequency", "jurisdictions", "keywords")
        labels = {"is_enabled": "Send me the digest"}
        widgets = {"frequency": forms.RadioSelect}
