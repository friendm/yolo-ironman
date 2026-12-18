import re
from urllib.parse import urlsplit

from django import forms
from django.core.validators import URLValidator

from . import images
from . import states as us_states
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
    logo = forms.ImageField(
        label="Logo (optional)",
        required=False,
        help_text=(
            "Shown in the circle at the top of your page instead of your initials. JPEG, PNG or WebP, up to 5 MB."
        ),
        widget=forms.FileInput,
    )
    remove_logo = forms.BooleanField(label="Remove my logo (show initials)", required=False)
    license_photo = forms.ImageField(
        label="Photo of your license (optional)",
        required=False,
        help_text=(
            "A photo or scan of your license card or certificate, shown on your page behind a “View license” "
            "button. JPEG, PNG or WebP, up to 5 MB. It's public: cover anything you don't want shown, like a home "
            "address or date of birth."
        ),
        widget=forms.FileInput,
    )
    remove_license_photo = forms.BooleanField(label="Remove my license photo", required=False)
    states = forms.MultipleChoiceField(
        label="States you work in",
        choices=us_states.STATES,
        widget=forms.CheckboxSelectMultiple,
        help_text="Tick every state you take jobs in. Shown on your page so customers know you cover them.",
        error_messages={"required": "Pick at least one state you work in."},
    )

    class Meta:
        model = Page
        fields = ["handle", "name", "trade", "states", "service_area", "bio", "phone", "show_text", "email", "license",
                  "insurance", "theme", "is_live"]  # fmt: skip
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3, "maxlength": 300}),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
        }
        labels = {"handle": "Page name"}
        help_texts = {"handle": "Your address: tradesbio.com/<name>. Changing it breaks QR codes you've printed."}

    field_order = ["handle", "name", "trade", "logo", "remove_logo", "states", "service_area", "bio", "phone",
                   "show_text", "email", "license", "license_photo", "remove_license_photo", "insurance", "theme",
                   "is_live"]  # fmt: skip

    # Uploaded images: the field, and the smallest and largest size kept (bio/images.py).
    IMAGES = {
        "logo": (images.LOGO_MIN_SIDE, images.LOGO_MAX_SIDE),
        "license_photo": (images.MIN_SIDE, images.MAX_SIDE),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "states" in self.fields:  # stored as "GA,SC"; the checkboxes want a list
            self.initial["states"] = self.instance.state_codes
        for name in self.IMAGES:
            if not images.enabled():  # no durable storage: no uploads
                del self.fields[name], self.fields[f"remove_{name}"]
                continue
            self.fields[name].widget.attrs["accept"] = images.ACCEPT
            if not getattr(self.instance, name):
                del self.fields[f"remove_{name}"]

    def clean_states(self):
        return us_states.join(self.cleaned_data["states"])

    def clean_handle(self):
        return clean_handle_value(self.cleaned_data["handle"], self.instance)

    def _clean_image(self, name):
        upload = self.cleaned_data.get(name)
        return images.clean(upload, *self.IMAGES[name]) if upload else None

    def clean_logo(self):
        return self._clean_image("logo")

    def clean_license_photo(self):
        return self._clean_image("license_photo")

    def save(self, commit=True):
        page = super().save(commit=False)
        names = list(self.IMAGES)
        saved = Page.objects.filter(pk=page.pk).values(*names).first() if page.pk else None
        old = saved or dict.fromkeys(names, "")
        for name in names:
            if self.cleaned_data.get(name):
                setattr(page, name, self.cleaned_data[name])
            elif self.cleaned_data.get(f"remove_{name}"):
                setattr(page, name, "")
            else:  # not on this form, or left empty: keep what's there
                setattr(page, name, old[name] or "")
        if commit:
            page.save()
            for name in names:
                if old[name] and old[name] != getattr(page, name).name:
                    images.delete(getattr(Page(**{name: old[name]}), name))
        return page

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
        error_messages={"required": "Paste or type the web address this link should open."},
        widget=forms.TextInput(attrs={"placeholder": "g.page/your-business", "inputmode": "url"}),
    )

    class Meta:
        model = Link
        fields = ["label", "url"]
        widgets = {
            "label": forms.TextInput(attrs={"placeholder": "Google reviews"}),
        }
        error_messages = {"label": {"required": "Give the link a name, like “Google reviews”."}}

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
    base = forms.modelform_factory(Page, form=PageForm, fields=list(fields), widgets=widgets)
    # PageForm declares the photo fields itself, so a factory form would show them on every step; keep them to
    # the step that asks for the photo (its "remove" box goes with it).
    wanted = set(fields) | {f"remove_{name}" for name in PageForm.IMAGES if name in fields}

    class StepForm(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            for name in [n for n in self.fields if n not in wanted]:
                del self.fields[name]

    return StepForm
