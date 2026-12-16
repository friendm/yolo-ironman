import os
import subprocess
import sys

BASE = {k: v for k, v in os.environ.items() if not k.startswith(("RAILWAY_", "DJANGO_"))}


def settings_debug(**env):
    """Load config.settings in a fresh interpreter with this environment; return DEBUG, or the error."""
    code = "import config.settings as s; print(s.DEBUG)"
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**BASE, "DATABASE_URL": "sqlite:///x.sqlite3", **env},
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or result.stderr.strip().splitlines()[-1]


def test_debug_works_locally():
    assert settings_debug(DJANGO_DEBUG="1") == "True"


def test_debug_is_ignored_on_railway():
    assert settings_debug(DJANGO_DEBUG="1", DJANGO_SECRET_KEY="x" * 50, RAILWAY_ENVIRONMENT="production") == "False"


def test_debug_cant_stand_in_for_a_secret_key_on_railway():
    error = settings_debug(DJANGO_DEBUG="1", RAILWAY_ENVIRONMENT="production")
    assert "ImproperlyConfigured" in error and "DJANGO_SECRET_KEY" in error
