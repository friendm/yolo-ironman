from django import forms

from .models import JURISDICTIONS, DigestPreference


class PreferenceForm(forms.ModelForm):
    jurisdictions = forms.MultipleChoiceField(
        choices=JURISDICTIONS,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        help_text="Leave all unchecked to get every area.",
    )

    class Meta:
        model = DigestPreference
        fields = ("is_enabled", "frequency", "jurisdictions", "keywords")
        labels = {"is_enabled": "Send me the digest"}
        widgets = {"frequency": forms.RadioSelect}
