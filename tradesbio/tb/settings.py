"""TradesBio: one simple link page per tradesperson (tradesbio.com/<handle>).

Runs as its own Railway service. It shares New Pulls' Postgres server but keeps its tables in their own schema
(DB_SCHEMA, default "tradesbio"), so neither app's migrations touch the other's tables.
"""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


SITE_NAME = "TradesBio"
# Shown in the terms and privacy pages. LEGAL_NAME is the business that runs the site (e.g. "Acme LLC"),
# LEGAL_STATE the state whose law governs the terms, CONTACT_EMAIL where people send privacy questions and
# reports about a page. Each part that needs a blank value stays off the pages.
LEGAL_NAME = os.environ.get("LEGAL_NAME", "").strip() or SITE_NAME
LEGAL_STATE = os.environ.get("LEGAL_STATE", "").strip()
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "").strip()
# The sister site recommended once an owner finishes setup ("Get leads today"). Empty turns the card off.
NEWPULLS_URL = os.environ.get("NEWPULLS_URL", "https://newpulls.com").strip().rstrip("/")
# Affiliate link for buying a domain (e.g. your GoDaddy link from CJ Affiliate). Empty hides the "Want your own web
# address?" card in the editor; when set, the card and the terms carry an affiliate disclosure.
DOMAIN_AFFILIATE_URL = os.environ.get("DOMAIN_AFFILIATE_URL", "").strip()
DOMAIN_AFFILIATE_NAME = os.environ.get("DOMAIN_AFFILIATE_NAME", "GoDaddy").strip() or "GoDaddy"
SITE_URL = os.environ.get("SITE_URL", "https://tradesbio.com").rstrip("/")

# Debug pages show settings, so they can never be on in production, whatever DJANGO_DEBUG says.
ON_RAILWAY = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_PROJECT_ID"))
DEBUG = env_bool("DJANGO_DEBUG", False) and not ON_RAILWAY

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            'Set DJANGO_SECRET_KEY. Generate one with: python -c "import secrets; print(secrets.token_urlsafe(50))"'
        )
    SECRET_KEY = "dev-only-insecure-key"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
if os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
    ALLOWED_HOSTS.append(os.environ["RAILWAY_PUBLIC_DOMAIN"])
if os.environ.get("RAILWAY_ENVIRONMENT"):
    ALLOWED_HOSTS.append("healthcheck.railway.app")  # Railway's deploy health check
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", SITE_URL)

# The admin lives at a secret path in production (e.g. "manage-7f3k9q"); without ADMIN_URL there is no admin.
ADMIN_URL = os.environ.get("ADMIN_URL", "admin" if DEBUG else "").strip("/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "bio",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "bio.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "tb.urls"
WSGI_APPLICATION = "tb.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "bio.context.site",
            ]
        },
    }
]

DB_SCHEMA = os.environ.get("DB_SCHEMA", "tradesbio")
DATABASES = {"default": dj_database_url.config(default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=60)}
if DATABASES["default"]["ENGINE"].endswith("postgresql"):
    DATABASES["default"].setdefault("OPTIONS", {})["options"] = f"-c search_path={DB_SCHEMA}"

CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "tb_cache"}}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]


# Uploaded license photos go to an S3-compatible bucket: the same Railway bucket as New Pulls is fine, since
# TradesBio's files live under their own "tradesbio/" folder in it. Use either the AWS_* names or the Railway
# bucket's own variable names (BUCKET, ENDPOINT, REGION, ACCESS_KEY_ID, SECRET_ACCESS_KEY) as variable references.
# Check it with `python manage.py check_bucket`. Without a bucket, photo uploads are off (Railway's disk is wiped
# on each deploy), except locally while developing.
def _bucket_env(name: str, railway_name: str) -> str:
    return (os.environ.get(name) or os.environ.get(railway_name) or "").strip()


BUCKET_NAME = _bucket_env("AWS_STORAGE_BUCKET_NAME", "BUCKET")
_BUCKET_STORAGE = {
    "BACKEND": "storages.backends.s3.S3Storage",
    "OPTIONS": {
        "bucket_name": BUCKET_NAME,
        "location": os.environ.get("BUCKET_FOLDER", "tradesbio"),
        "endpoint_url": _bucket_env("AWS_S3_ENDPOINT_URL", "ENDPOINT") or None,
        "region_name": _bucket_env("AWS_S3_REGION_NAME", "REGION") or None,
        "access_key": _bucket_env("AWS_ACCESS_KEY_ID", "ACCESS_KEY_ID"),
        "secret_key": _bucket_env("AWS_SECRET_ACCESS_KEY", "SECRET_ACCESS_KEY"),
        "addressing_style": os.environ.get("AWS_S3_ADDRESSING_STYLE") or None,
        "default_acl": None,  # private: the site serves the files itself
        "querystring_auth": True,
        "file_overwrite": False,
    },
}
MEDIA_ROOT = BASE_DIR / "media"
LICENSE_PHOTOS_ENABLED = env_bool("LICENSE_PHOTOS_ENABLED", bool(BUCKET_NAME) or DEBUG)
STORAGES = {
    "default": _BUCKET_STORAGE if BUCKET_NAME else {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

LOGIN_URL = "bio:login"

# Sign-in links in emails stay valid for this long and work once.
LOGIN_LINK_MINUTES = int(os.environ.get("LOGIN_LINK_MINUTES", "20"))
PASSWORD_RESET_TIMEOUT = LOGIN_LINK_MINUTES * 60  # the sign-in link token reuses Django's reset-token generator
SESSION_COOKIE_AGE = 60 * 60 * 24 * 60  # 60 days: people sign in from a phone and stay signed in

# Email: Resend's HTTPS API when RESEND_API_KEY is set (Railway's plans block SMTP), else print to the console.
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip().strip("\"'").strip()  # pasted quotes or spaces
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))
EMAIL_BACKEND = "tb.email.ResendEmailBackend" if RESEND_API_KEY else "django.core.mail.backends.console.EmailBackend"
# Send sign-in emails after the response instead of making the visitor wait (tb/background.py).
BACKGROUND_TASKS = env_bool("BACKGROUND_TASKS", True)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", f"{SITE_NAME} <noreply@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# Content-Security-Policy: no inline scripts or styles anywhere, so everything is 'self'.
# Google Analytics 4 for TradesBio's own pages (home, sign-up, setup, editor, about), not the tradespeople's
# public pages. Its own property, separate from New Pulls: Admin > Data streams > the tradesbio.com stream.
GOOGLE_ANALYTICS_ID = os.environ.get("GOOGLE_ANALYTICS_ID", "").strip()
# Google Tag Manager (static/gtm.js) is always on, so the policy always allows it and Google Analytics. Any other
# vendor's tag added in Tag Manager needs its hosts added here, or the browser blocks it.
_GA_SCRIPT = " https://www.googletagmanager.com"
_GA_HOSTS = " https://www.googletagmanager.com https://*.google-analytics.com https://*.analytics.google.com"

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'" + _GA_SCRIPT,
        "style-src 'self'",
        "img-src 'self' data:" + _GA_HOSTS,
        "font-src 'self'",
        "connect-src 'self'" + _GA_HOSTS,
        "frame-src 'none'",
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
    ]
    + ([] if DEBUG else ["upgrade-insecure-requests"])
)
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# Railway marks everything on stderr as an error, and Python logs everything to stderr by default, so routine
# progress lines ("detroit_arcgis: 0 offset 0, 75 features") showed up red. Info and warnings go to stdout,
# errors to stderr, each line tagged with its level.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"below_error": {"()": "django.utils.log.CallbackFilter", "callback": lambda r: r.levelno < 40}},
    "formatters": {"plain": {"format": "%(levelname)s %(name)s: %(message)s"}},
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "filters": ["below_error"],
            "formatter": "plain",
        },
        "stderr": {"class": "logging.StreamHandler", "level": "ERROR", "formatter": "plain"},
    },
    "root": {"handlers": ["stdout", "stderr"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    "loggers": {"django.db.backends": {"level": "WARNING"}},
}

SENTRY_DSN = os.environ.get("SENTRY_DSN", "").strip()
if SENTRY_DSN:
    import sentry_sdk

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=os.environ.get("RAILWAY_ENVIRONMENT_NAME") or "production",
        release=os.environ.get("RAILWAY_GIT_COMMIT_SHA") or None,
        send_default_pii=False,
    )
