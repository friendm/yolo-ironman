"""Settings for the test suite: SQLite, no real email, dummy Stripe keys."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret-key-not-for-production-0123456789abcdefghij")
os.environ.setdefault("DATABASE_URL", "sqlite://:memory:")
os.environ.setdefault("SITE_URL", "https://permits.example.com")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "testserver,permits.example.com")
os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_dummy")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "whsec_test_dummy")
os.environ.setdefault("STRIPE_PRICE_ID", "price_test_dummy")
os.environ.setdefault("DJANGO_SECURE_SSL_REDIRECT", "0")
os.environ.setdefault("ADMIN_URL", "secret-admin")
os.environ.setdefault("PRO_ENABLED", "1")  # the Pro flows are tested; tests of free-only mode turn it off
os.environ.setdefault("ADVERTISE_ENABLED", "1")  # the Advertise flow is tested; tests of the switch turn it off
os.environ.pop("EMAIL_HOST", None)

from .settings import *  # noqa: E402,F403

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
BACKGROUND_TASKS = False  # run them inline so tests see the email in mail.outbox
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
SPONSOR_IMAGES_ENABLED = True
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
