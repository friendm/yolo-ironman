import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from . import states as us_states

HANDLE_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,28})[a-z0-9]$")

# Handles that would clash with the site's own pages, or that could pass as official.
RESERVED_HANDLES = {
    "about", "account", "accounts", "admin", "api", "app", "billing", "blog", "contact", "dashboard", "edit",
    "favicon-ico", "go", "healthz", "help", "home", "login", "logout", "media", "new", "newpulls", "official",
    "privacy", "robots-txt", "root", "security", "settings", "setup", "signup", "static", "staff", "support", "terms",
    "tradesbio", "www",
}  # fmt: skip


def validate_handle(value: str) -> None:
    if not HANDLE_RE.match(value):
        raise ValidationError(
            "Use 3–30 lowercase letters, numbers or dashes, starting and ending with a letter or number."
        )
    if value in RESERVED_HANDLES or value == settings.ADMIN_URL.lower():
        raise ValidationError("That name is reserved. Try another.")


class Page(models.Model):
    THEMES = [
        ("slate", "Slate"),
        ("navy", "Navy"),
        ("forest", "Forest green"),
        ("safety", "Safety orange"),
        ("brick", "Brick red"),
    ]

    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="page")
    handle = models.CharField(max_length=30, unique=True, validators=[validate_handle])
    name = models.CharField("business name", max_length=80, blank=True)
    trade = models.CharField(max_length=80, blank=True, help_text="For example: Licensed electrician.")
    service_area = models.CharField(max_length=120, blank=True, help_text="For example: Atlanta and Gwinnett.")
    states = models.CharField(
        "states you work in",
        max_length=200,
        blank=True,
        help_text="Comma-separated state codes (bio/states.py). Owners must pick at least one; see bio/forms.py.",
    )
    bio = models.TextField(max_length=300, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    show_text = models.BooleanField("show a Text button", default=True)
    email = models.EmailField("contact email", blank=True)
    license = models.CharField("license number", max_length=60, blank=True)
    license_photo = models.ImageField("license photo", upload_to="licenses/", blank=True)
    insurance = models.CharField(
        max_length=120,
        blank=True,
        help_text="For example: General liability $2M, workers' comp. Insured with State Farm.",
    )
    logo = models.ImageField(upload_to="logos/", blank=True, help_text="Shown instead of the initials.")
    theme = models.CharField(max_length=10, choices=THEMES, default="slate")
    is_live = models.BooleanField("page is public", default=True)
    is_disabled = models.BooleanField(default=False, help_text="Hidden by an admin (abuse). The owner can't undo it.")
    views = models.PositiveIntegerField(default=0)
    setup_done = models.BooleanField(default=False, help_text="Finished the guided setup (bio/setup.py).")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.handle

    def get_absolute_url(self):
        return reverse("bio:page", args=[self.handle])

    @property
    def public_url(self) -> str:
        return f"{settings.SITE_URL}{self.get_absolute_url()}"

    @property
    def is_public(self) -> bool:
        return self.is_live and not self.is_disabled

    @property
    def title(self) -> str:
        return self.name or self.handle

    @property
    def initials(self) -> str:
        words = [w for w in re.split(r"[\s&-]+", self.title) if w and w[0].isalnum()]
        return "".join(w[0] for w in words[:2]).upper() or self.handle[:1].upper()

    @property
    def state_codes(self) -> list[str]:
        return us_states.parse(self.states)

    @property
    def states_text(self) -> str:
        """For people: "Georgia and South Carolina", or codes when there are more than three."""
        return us_states.describe(self.state_codes)

    @property
    def license_photo_url(self) -> str:
        """Served by the site (bio:license_photo); the random file name changes on every upload."""
        if not self.license_photo:
            return ""
        return reverse("bio:license_photo", args=[self.handle, self.license_photo.name.rsplit("/", 1)[-1]])

    @property
    def logo_url(self) -> str:
        """Served by the site (bio:logo), like the license photo."""
        if not self.logo:
            return ""
        return reverse("bio:logo", args=[self.handle, self.logo.name.rsplit("/", 1)[-1]])

    @property
    def phone_digits(self) -> str:
        digits = re.sub(r"\D", "", self.phone)
        if len(digits) == 10:
            digits = "1" + digits
        return f"+{digits}" if digits else ""


class Link(models.Model):
    MAX_PER_PAGE = 20

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="links")
    label = models.CharField(max_length=60)
    url = models.URLField("web address", max_length=500)
    position = models.PositiveIntegerField(default=0)
    clicks = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return self.label
