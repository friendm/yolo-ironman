import re
from urllib.parse import urlsplit

from django import forms
from django.core.validators import URLValidator

from .models import Link, Page, validate_handle


def clean_handle_value(value: str, instance: Page | None = None) -> str:
    handle = value.strip().lower().lstrip("@")
    validate_handle(handle)
    taken = Page.objects.filter(handle=handle)
    if instance is not None:
        taken = taken.exclude(pk=instance.pk)
    if taken.exists():
        raise forms.ValidationError("That name is taken. Try another.")
    return handle


class SignupForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@email.com"}))
    handle = forms.CharField(
        label="Your page name",
        max_length=31,
        widget=forms.TextInput(attrs={"placeholder": "mikeselectric", "autocapitalize": "none", "spellcheck": "false"}),
    )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_handle(self):
        return clean_handle_value(self.cleaned_data["handle"])


class LoginForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@email.com"}))

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class PageForm(forms.ModelForm):
    class Meta:
        model = Page
        fields = ["handle", "name", "trade", "service_area", "bio", "phone", "show_text", "email", "license", "theme",
                  "is_live"]  # fmt: skip
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3, "maxlength": 300}),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
        }
        labels = {"handle": "Page name"}
        help_texts = {"handle": "Your address: tradesbio.com/<name>. Changing it breaks QR codes you've printed."}

    def clean_handle(self):
        return clean_handle_value(self.cleaned_data["handle"], self.instance)

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        digits = re.sub(r"\D", "", phone)
        if phone and not 10 <= len(digits) <= 15:
            raise forms.ValidationError("Enter a full phone number, with area code.")
        return phone


class LinkForm(forms.ModelForm):
    # A plain text field, so "g.page/acme" is accepted and given https:// below (Django's URLField adds http://).
    url = forms.CharField(
        label="Web address",
        max_length=500,
        widget=forms.TextInput(attrs={"placeholder": "g.page/your-business", "inputmode": "url"}),
    )

    class Meta:
        model = Link
        fields = ["label", "url"]
        widgets = {
            "label": forms.TextInput(attrs={"placeholder": "Google reviews"}),
        }

    def clean_url(self):
        url = self.cleaned_data["url"].strip()
        if not re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
            url = "https://" + url
        # Only web addresses: javascript:, data: and the like could run code on the page.
        if urlsplit(url).scheme.lower() not in ("http", "https"):
            raise forms.ValidationError("Use a web address starting with https://.")
        URLValidator(schemes=["http", "https"])(url)
        return url


def step_form(fields: tuple[str, ...]) -> type[forms.ModelForm]:
    """PageForm limited to one setup step's fields (bio/setup.py), with the same widgets and checks."""
    widgets = {"theme": forms.RadioSelect} if "theme" in fields else None
    return forms.modelform_factory(Page, form=PageForm, fields=list(fields), widgets=widgets)
