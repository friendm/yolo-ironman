"""Django settings. Everything that differs between environments comes from environment variables;
see .env.example."""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


# Debug pages show every URL (the secret admin path too) and most settings to anyone who triggers an error,
# so they never turn on in a Railway deployment, whatever DJANGO_DEBUG says.
ON_RAILWAY = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_PROJECT_ID"))
DEBUG = env_bool("DJANGO_DEBUG", False) and not ON_RAILWAY

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            "Set DJANGO_SECRET_KEY (generate one with: "
            'python -c "import secrets; print(secrets.token_urlsafe(50))"). '
            "DJANGO_DEBUG=1 is for local development only and is ignored on Railway."
        )
    SECRET_KEY = "dev-only-insecure-key"

# Public base URL, used in emails and Stripe redirect URLs. No trailing slash.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")
SITE_NAME = os.environ.get("SITE_NAME", "New Pulls")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
if os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
    ALLOWED_HOSTS.append(os.environ["RAILWAY_PUBLIC_DOMAIN"])
if os.environ.get("RAILWAY_ENVIRONMENT"):
    ALLOWED_HOSTS.append("healthcheck.railway.app")  # Railway's deploy health check
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", SITE_URL)

# The admin lives at a secret path in production (e.g. "manage-7f3k9q"), so /admin/ is a 404.
ADMIN_URL = os.environ.get("ADMIN_URL", "admin" if DEBUG else "").strip("/")
if not ADMIN_URL:
    raise ImproperlyConfigured(
        'Set ADMIN_URL to a hard-to-guess path, e.g. python -c "import secrets; print(secrets.token_urlsafe(9))"'
    )
ADMIN_URL += "/"
# Staff must enter a code from an authenticator app to sign in to the admin.
ADMIN_REQUIRE_2FA = env_bool("ADMIN_REQUIRE_2FA", True)

# How many proxies in front of the app append to X-Forwarded-For. Railway's edge is one.
# Used to find the visitor's real IP for login lockouts and rate limits; 0 trusts only the socket.
TRUSTED_PROXY_COUNT = int(os.environ.get("TRUSTED_PROXY_COUNT", "1" if os.environ.get("RAILWAY_ENVIRONMENT") else "0"))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "axes",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.microsoft",
    "accounts",
    "billing",
    "records",
    "digests",
    "sponsors",
    "marketing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "marketing.attribution.AttributionMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Last, per django-axes: turns a locked-out sign-in into the lockout page.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "config.context_processors.site",
                "marketing.tracking.ads",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Postgres in production (Railway sets DATABASE_URL); SQLite for local development and tests.
# Without DEBUG, a missing DATABASE_URL is an error: falling back to a SQLite file inside the container would
# "migrate" a throwaway file that's lost on every deploy, while the real database stays empty.
if not DEBUG and not os.environ.get("DATABASE_URL", "").strip():
    raise ImproperlyConfigured(
        "Set DATABASE_URL (on Railway: a reference to the Postgres service's DATABASE_URL), "
        "or DJANGO_DEBUG=1 for local development."
    )
DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
        conn_health_checks=True,
    )
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
AUTHENTICATION_BACKENDS = [
    # First, so a locked-out username/IP is refused before its password is checked.
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# "Continue with Google / Microsoft" (django-allauth, social sign-in only: our own views keep handling email
# sign-up, passwords and confirmation). Each button appears once its OAuth client ID and secret are set.
# Redirect URIs to register: <SITE_URL>/accounts/google/login/callback/ and
# <SITE_URL>/accounts/microsoft/login/callback/.
SOCIAL_APPS = {
    provider: {"client_id": os.environ[f"{env}_CLIENT_ID"], "secret": os.environ[f"{env}_CLIENT_SECRET"]}
    for provider, env in (("google", "GOOGLE_OAUTH"), ("microsoft", "MICROSOFT_OAUTH"))
    if os.environ.get(f"{env}_CLIENT_ID") and os.environ.get(f"{env}_CLIENT_SECRET")
}
SOCIALACCOUNT_PROVIDERS = {
    "google": {"SCOPE": ["openid", "email"], "AUTH_PARAMS": {"prompt": "select_account"}},
    # "common": personal (Outlook.com, Hotmail) and work or school accounts.
    "microsoft": {"TENANT": "common", "SCOPE": ["User.Read"]},
}
for _provider, _app in SOCIAL_APPS.items():
    SOCIALACCOUNT_PROVIDERS[_provider]["APPS"] = [_app]
SOCIALACCOUNT_ONLY = True
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*"]
ACCOUNT_EMAIL_VERIFICATION = "none"  # our own confirmation email covers addresses the provider didn't verify
SOCIALACCOUNT_EMAIL_VERIFICATION = "none"
SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True  # a provider-verified email signs in to the account with that email
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
SOCIALACCOUNT_LOGIN_ON_GET = False  # the buttons POST, with a CSRF token
SOCIALACCOUNT_STORE_TOKENS = False
SOCIALACCOUNT_ADAPTER = "accounts.social.SocialAdapter"
ACCOUNT_SIGNUP_REDIRECT_URL = "digests:preferences"  # a new account picks (or checks) its areas first
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "account"
LOGOUT_REDIRECT_URL = "home"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]


# Uploaded files (sponsor images) go to an S3-compatible bucket when one is configured: a Railway bucket,
# Cloudflare R2 or S3. Either the AWS_* names below, or a Railway bucket's own variable names (BUCKET, ENDPOINT,
# REGION, ACCESS_KEY_ID, SECRET_ACCESS_KEY) added to the service as variable references. Check it works with
# `python manage.py check_bucket`.
def _bucket_env(name: str, railway_name: str) -> str:
    return (os.environ.get(name) or os.environ.get(railway_name) or "").strip()


BUCKET_NAME = _bucket_env("AWS_STORAGE_BUCKET_NAME", "BUCKET")
_BUCKET_STORAGE = {
    "BACKEND": "storages.backends.s3.S3Storage",
    "OPTIONS": {
        "bucket_name": BUCKET_NAME,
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
# Sponsor image uploads: on with a bucket, or locally while developing (Railway's own disk doesn't keep files).
SPONSOR_IMAGES_ENABLED = env_bool("SPONSOR_IMAGES_ENABLED", bool(BUCKET_NAME) or DEBUG)
STORAGES = {
    "default": _BUCKET_STORAGE if BUCKET_NAME else {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# A database cache so rate-limit counters are shared by every web worker (create it with
# `manage.py createcachetable`, which the Railway pre-deploy step runs). Local development uses memory.
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
        if DEBUG
        else {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "django_cache"}
    )
}

# Email: Resend's HTTPS API when RESEND_API_KEY is set (Railway's Free/Trial/Hobby plans block SMTP), else SMTP
# when EMAIL_HOST is set, otherwise print to the console. Sends give up after EMAIL_TIMEOUT seconds, well inside
# gunicorn's 30-second request limit, so a mail outage can't hang a signup.
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip().strip("\"'").strip()  # pasted quotes or spaces
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
if RESEND_API_KEY:
    EMAIL_BACKEND = "config.email.ResendEmailBackend"
elif EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
# Send sign-up and password reset emails after the response instead of making the visitor wait (config/background.py).
BACKGROUND_TASKS = env_bool("BACKGROUND_TASKS", True)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", f"{SITE_NAME} <noreply@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
# Who gets operational alerts (a permit source broken or gone quiet): comma-separated emails.
ADMINS = [("Admin", e.strip()) for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()]

# Stripe
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
# Pro (paid plans). Off: the site is free and sponsor-supported only. Pro pages, prices and upgrade
# prompts are hidden and new checkouts are closed; anyone already on Pro keeps it.
PRO_ENABLED = env_bool("PRO_ENABLED", False)
# Selling sponsor slots (the Advertise page). Off until the digest has enough readers: the page and its links
# are hidden. Sponsors already running (or added in the admin) still appear in digests, and their click links
# and reports keep working.
ADVERTISE_ENABLED = env_bool("ADVERTISE_ENABLED", False)
# Pro is sold per metro. STRIPE_PRICE_ID is the one-metro price; STRIPE_PRICE_ID_ALL (optional) covers
# every metro. Without it, only the one-metro plan is offered.
STRIPE_PRICE_ID = os.environ.get("STRIPE_PRICE_ID", "")
STRIPE_PRICE_ID_ALL = os.environ.get("STRIPE_PRICE_ID_ALL", "")
# Shown on the pricing page; the amounts actually charged are whatever the Stripe prices are set to.
PRICE_DISPLAY = os.environ.get("PRICE_DISPLAY", "$49/month")
# The sister site advertised in the sponsor slot of free digests when no paying sponsor fits
# (sponsors/placement.house_ad). Set TRADESBIO_URL to an empty value to leave the slot empty instead.
TRADESBIO_URL = os.environ.get("TRADESBIO_URL", "https://tradesbio.com").strip().rstrip("/")
PRICE_DISPLAY_ALL = os.environ.get("PRICE_DISPLAY_ALL", "$149/month")
# Days between changes of a one-metro plan's metro.
METRO_CHANGE_DAYS = int(os.environ.get("METRO_CHANGE_DAYS", "30"))

# Digests leave out records whose type contains any of these words (case-insensitive). Atlanta's
# Building search also returns licenses, tree cases, complaints and the like.
DIGEST_EXCLUDE_TYPE_WORDS = env_list(
    "DIGEST_EXCLUDE_TYPE_WORDS",
    "License,Arborist,Open Record Request,Zoning Verification,Complaint,Impact Fees,Garage Sale,"
    "Traffic Control,Noise,Transportation Permit",
)
# Accela "TMP" records are applications started online but not yet submitted; they usually come
# back under a permanent number, so they are left out unless this is on.
DIGEST_INCLUDE_TEMPORARY = env_bool("DIGEST_INCLUDE_TEMPORARY", False)

# The free plan: no card, email confirmed, weekly, a limited slice, contractor names without phone or
# license, sponsor messages. Paid subscribers get daily digests, every area and target, full contractor
# details and no sponsors.
FREE_FREQUENCY = os.environ.get("FREE_FREQUENCY", "weekly")
FREE_MAX_AREAS = int(os.environ.get("FREE_MAX_AREAS", "1"))
# 0 = every lead type on the free plan (the default); a number caps it.
FREE_MAX_TARGETS = int(os.environ.get("FREE_MAX_TARGETS", "0"))
FREE_MAX_PERMITS = int(os.environ.get("FREE_MAX_PERMITS", "150"))
FREE_SHOW_CONTRACTOR_CONTACT = env_bool("FREE_SHOW_CONTRACTOR_CONTACT", False)
FREE_MAX_FOLLOWS = int(os.environ.get("FREE_MAX_FOLLOWS", "3"))

# Self-serve sponsorships (the Advertise page): a weekly price per slot, how many sponsors may share one
# area and lead type at once, and who reviews new orders.
SPONSOR_WEEKLY_PRICE_CENTS = int(os.environ.get("SPONSOR_WEEKLY_PRICE_CENTS", "15000"))
SPONSOR_MAX_PER_SLOT = int(os.environ.get("SPONSOR_MAX_PER_SLOT", "2"))
SPONSOR_MAX_WEEKS = int(os.environ.get("SPONSOR_MAX_WEEKS", "12"))
SPONSOR_REVIEW_EMAIL = os.environ.get("SPONSOR_REVIEW_EMAIL", "")

# Sign-in lockout (django-axes): 5 failures for one username from one IP locks that pair for 30 minutes.
# Counting the pair, not the username alone, means nobody can lock a customer out from elsewhere.
AXES_FAILURE_LIMIT = int(os.environ.get("AXES_FAILURE_LIMIT", "5"))
AXES_COOLOFF_TIME = float(os.environ.get("AXES_COOLOFF_HOURS", "0.5"))
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "accounts/locked_out.html"
AXES_CLIENT_IP_CALLABLE = "config.net.client_ip"
AXES_USERNAME_FORM_FIELD = "username"
AXES_VERBOSE = False

# Per-IP limits on forms that send email or create accounts: (requests, seconds).
RATE_LIMITS = {
    "signup": (10, 3600),
    "free_signup": (10, 3600),
    "sponsor_order": (20, 3600),
    "password_reset": (5, 3600),
}

# Authenticator codes for the admin (django-otp)
OTP_TOTP_ISSUER = SITE_NAME

# Google Ads conversion tracking (marketing app). Off unless GOOGLE_ADS_ID ("AW-123456789") is set.
# Each label comes from a conversion action in Google Ads (Goals > Conversions > the action > Tag setup).
GOOGLE_ADS_ID = os.environ.get("GOOGLE_ADS_ID", "").strip()
GOOGLE_ADS_SIGNUP_LABEL = os.environ.get("GOOGLE_ADS_SIGNUP_LABEL", "").strip()
GOOGLE_ADS_PRO_LABEL = os.environ.get("GOOGLE_ADS_PRO_LABEL", "").strip()
GOOGLE_ADS_SPONSOR_LABEL = os.environ.get("GOOGLE_ADS_SPONSOR_LABEL", "").strip()
# Google Analytics 4 for this site (Admin > Data streams > the newpulls.com stream: "G-XXXXXXXXXX"). Off unless
# set. TradesBio has its own GOOGLE_ANALYTICS_ID on its own service, so each site reports to its own property.
GOOGLE_ANALYTICS_ID = os.environ.get("GOOGLE_ANALYTICS_ID", "").strip()
# Value reported for a Pro conversion (first month), and the names used in the offline-conversion export.
PRO_CONVERSION_VALUE = float(os.environ.get("PRO_CONVERSION_VALUE", "49"))
PRO_ALL_CONVERSION_VALUE = float(os.environ.get("PRO_ALL_CONVERSION_VALUE", "149"))
GOOGLE_ADS_PRO_CONVERSION_NAME = os.environ.get("GOOGLE_ADS_PRO_CONVERSION_NAME", "Pro subscription")
# Postal address printed in every digest's footer (CAN-SPAM requires one in commercial email).
MAILING_ADDRESS = os.environ.get("MAILING_ADDRESS", "").strip()
# Referrals: when someone you referred first subscribes to Pro, you get a month of Pro: this much Stripe
# credit if you pay already, otherwise REFERRAL_PRO_DAYS of Pro features.
REFERRAL_CREDIT_CENTS = int(os.environ.get("REFERRAL_CREDIT_CENTS", "4900"))
REFERRAL_PRO_DAYS = int(os.environ.get("REFERRAL_PRO_DAYS", "30"))
# Where privacy questions and requests go (shown on the privacy policy).
PRIVACY_CONTACT_EMAIL = os.environ.get("PRIVACY_CONTACT_EMAIL", "")
# Who the Terms of Service are with (e.g. "New Pulls LLC"), and the state whose law governs them (e.g. "Georgia").
# Without a state the governing-law clause is left out.
LEGAL_NAME = os.environ.get("LEGAL_NAME", "").strip() or SITE_NAME
LEGAL_STATE = os.environ.get("LEGAL_STATE", "").strip()

# Content-Security-Policy. Pages use no inline scripts or styles, so everything is 'self'. Stripe's
# hosts are allowed as form targets because subscribe and billing forms redirect to them. Google's
# ad hosts are added only when Google Ads tracking is configured.
_ADS_SCRIPT = (
    " https://www.googletagmanager.com https://www.googleadservices.com https://www.google.com"
    " https://googleads.g.doubleclick.net"
)
_ADS_IMG = (
    " https://www.googletagmanager.com https://www.googleadservices.com https://www.google.com"
    " https://googleads.g.doubleclick.net https://*.doubleclick.net"
)
_ADS_CONNECT = (
    " https://www.google.com https://www.googleadservices.com https://googleads.g.doubleclick.net"
    " https://*.doubleclick.net https://www.googletagmanager.com"
)
# Google Analytics 4: its tag script, and the hits it sends.
_GA_SCRIPT = " https://www.googletagmanager.com"
_GA_HOSTS = " https://www.googletagmanager.com https://*.google-analytics.com https://*.analytics.google.com"
# Google Tag Manager (static/js/gtm.js) is always on, so the policy always allows it and Google Analytics. Any
# other vendor's tag added in Tag Manager needs its hosts added here, or the browser blocks it.
# Reddit Ads pixel: its script, and where it sends events (hosts named in Reddit's and integrators' docs).
REDDIT_PIXEL_ID = os.environ.get("REDDIT_PIXEL_ID", "").strip()
_RD_SCRIPT = " https://www.redditstatic.com"
_RD_HOSTS = " https://alb.reddit.com https://pixel-config.reddit.com https://pixel.reddit.com"
_ADS = bool(GOOGLE_ADS_ID)
_RD = bool(REDDIT_PIXEL_ID)


def _csp_hosts(*parts: str) -> str:
    """Join host lists without repeats, so a host both tags need is listed once."""
    hosts = dict.fromkeys(h for part in parts for h in part.split())
    return "".join(f" {h}" for h in hosts)


CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'" + _csp_hosts(_ADS_SCRIPT if _ADS else "", _GA_SCRIPT, _RD_SCRIPT if _RD else ""),
        "style-src 'self'",
        # blob: the ad image preview
        "img-src 'self' data: blob:" + _csp_hosts(_ADS_IMG if _ADS else "", _GA_HOSTS, _RD_HOSTS if _RD else ""),
        "font-src 'self'",
        "connect-src 'self'" + _csp_hosts(_ADS_CONNECT if _ADS else "", _GA_HOSTS, _RD_HOSTS if _RD else ""),
        "frame-src " + ("https://td.doubleclick.net https://www.googletagmanager.com" if _ADS else "'none'"),
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
        "form-action 'self' https://checkout.stripe.com https://billing.stripe.com"
        + (" https://accounts.google.com" if "google" in SOCIAL_APPS else "")
        + (" https://login.microsoftonline.com" if "microsoft" in SOCIAL_APPS else ""),
    ]
    + ([] if DEBUG else ["upgrade-insecure-requests"])
)
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"

# Security
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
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

# Error monitoring (sentry.io): on when SENTRY_DSN is set. Server-side only, so the CSP is unchanged.
# No personal data is sent: no IP addresses, cookies, request bodies or user emails.
SENTRY_DSN = os.environ.get("SENTRY_DSN", "").strip()
if SENTRY_DSN:
    import sentry_sdk

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=os.environ.get("SENTRY_ENVIRONMENT") or os.environ.get("RAILWAY_ENVIRONMENT_NAME") or "production",
        release=os.environ.get("RAILWAY_GIT_COMMIT_SHA") or None,
        send_default_pii=False,
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0")),
    )
