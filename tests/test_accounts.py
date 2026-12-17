import re

import pytest
from django.test import override_settings
from django.urls import reverse

from accounts.models import User
from digests.models import DigestPreference

from . import factories

pytestmark = pytest.mark.django_db


def test_signup_creates_user_and_digest_then_goes_to_payment(client):
    resp = client.post(
        reverse("signup"),
        {
            "email": "New@Example.com",
            "company": "Acme",
            "password1": "a-long-pass-phrase",
            "password2": "a-long-pass-phrase",
        },
    )
    assert resp.status_code == 302 and resp.url == reverse("billing:subscribe")
    user = User.objects.get()
    assert user.email == "new@example.com"
    assert DigestPreference.objects.filter(user=user, is_enabled=True).exists()
    assert client.get(reverse("account")).status_code == 200


def test_signup_rejects_existing_email(client):
    factories.user(email="pat@example.com")
    resp = client.post(
        reverse("signup"),
        {"email": "PAT@example.com", "password1": "a-long-pass-phrase", "password2": "a-long-pass-phrase"},
    )
    assert resp.status_code == 200
    assert "already exists" in resp.content.decode()
    assert User.objects.count() == 1


def test_login_with_email(client):
    factories.user(email="pat@example.com", password="correct-horse-battery")
    resp = client.post(reverse("login"), {"username": "pat@example.com", "password": "correct-horse-battery"})
    assert resp.status_code == 302 and resp.url == reverse("account")


def test_account_requires_login(client):
    resp = client.get(reverse("account"))
    assert resp.status_code == 302 and resp.url.startswith(reverse("login"))


@pytest.mark.parametrize("name", ["home", "login", "signup", "password_reset"])
def test_public_pages_render_without_inline_scripts_or_styles(client, name):
    resp = client.get(reverse(name))
    html = resp.content.decode()
    assert resp.status_code == 200
    # JSON-LD blocks are data, not code (browsers don't run them); anything else would be inline script.
    html = re.sub(r'<script type="application/ld\+json">.*?</script>', "", html, flags=re.S)
    # Our own script files are allowed by the CSP (script-src 'self'); an empty tag pointing at /static/ is not inline.
    html = re.sub(r'<script src="/static/[\w./-]+" defer></script>', "", html)
    assert "<script" not in html and "style=" not in html and "<style" not in html


def test_account_shows_subscription_state(client):
    u = factories.user(active=True)
    client.force_login(u)
    assert "Active" in client.get(reverse("account")).content.decode()


def test_password_reset_sends_email(client, mailoutbox):
    factories.user(email="pat@example.com")
    client.post(reverse("password_reset"), {"email": "pat@example.com"})
    assert len(mailoutbox) == 1 and "/password/reset/" in mailoutbox[0].body


def test_home_page_states_coverage_from_the_sources(client):
    from config.context_processors import coverage

    c = coverage()
    assert c["jurisdictions"] > 40 and c["states"] >= 20
    page = client.get("/").content.decode()
    assert f"Live in {c['jurisdictions']}+ cities and counties" in page
    assert f"<b>{c['states']} + DC</b><span>states</span>" in page


@pytest.mark.django_db
@override_settings(PRO_ENABLED=False)
def test_login_page_links_straight_to_free_signup_in_free_only_mode(client):
    html = client.get(reverse("login")).content.decode()
    assert "Create a free account" in html and reverse("free_signup") in html


def test_password_reset_reaches_accounts_without_a_password(client, mailoutbox):
    """Free sign-ups and Google/Microsoft accounts have no password; "Forgot your password?" must still email them."""
    from accounts.models import User

    User.objects.create_user(email="free@example.com")  # no password, like a free sign-up
    client.post(reverse("password_reset"), {"email": "FREE@example.com"})
    assert len(mailoutbox) == 1
    message = mailoutbox[0]
    assert message.to == ["free@example.com"]
    html = message.alternatives[0][0]
    assert (
        "Choose a new password" in html
        and "Set your password" in html
        and 'href="http://testserver/password/reset/' in html
    )


def test_password_reset_skips_inactive_and_unknown_accounts(client, mailoutbox):
    from accounts.models import User

    User.objects.create_user(email="gone@example.com", password="x-long-password-1", is_active=False)
    client.post(reverse("password_reset"), {"email": "gone@example.com"})
    client.post(reverse("password_reset"), {"email": "nobody@example.com"})
    assert mailoutbox == []
