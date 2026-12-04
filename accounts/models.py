from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra):
        if not email:
            raise ValueError("An email address is required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self._create_user(email, password, **extra)


class User(AbstractUser):
    """A customer or staff member. Signs in with their email address; there is no username."""

    username = None
    email = models.EmailField("email address", unique=True)
    company = models.CharField(max_length=200, blank=True)
    # Set when the user clicks the confirmation link (free sign-up) or a paid subscription starts.
    # Free digests only go to confirmed addresses.
    email_confirmed_at = models.DateTimeField(null=True, blank=True)
    # First-touch marketing source at sign-up: Google Ads click ID (gclid/gbraid/wbraid) with its time,
    # and utm_* tags. Used to upload offline conversions (a Pro upgrade weeks after the click).
    attribution = models.JSONField(default=dict, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    objects = UserManager()

    def __str__(self):
        return self.email

    @property
    def has_active_subscription(self) -> bool:
        sub = getattr(self, "subscription", None)
        return bool(sub and sub.is_active)
