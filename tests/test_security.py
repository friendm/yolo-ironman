from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.models import User
from config.net import client_ip

from . import factories

pytestmark = pytest.mark.django_db
PASSWORD = "correct-horse-battery"
ADMIN = "/secret-admin/"


def login(client, email, password, ip="203.0.113.5"):
    return client.post(reverse("login"), {"username": email, "password": password}, REMOTE_ADDR=ip)


# 1. Sign-in lockout and rate limits


def test_five_wrong_passwords_lock_that_user_from_that_ip(client):
    factories.user(email="pat@example.com", password=PASSWORD)
    for _ in range(4):
        assert login(client, "pat@example.com", "wrong").status_code == 200
    # The fifth failure locks the pair; after that even the right password is refused.
    assert login(client, "pat@example.com", "wrong").status_code == 429
    resp = login(client, "pat@example.com", PASSWORD)
    assert resp.status_code == 429 and "Too many sign-in attempts" in resp.content.decode()
    # The same account from another network still works, so an attacker can't lock customers out.
    assert login(client, "pat@example.com", PASSWORD, ip="198.51.100.7").status_code == 302


def test_successful_login_resets_the_failure_count(client):
    factories.user(email="pat@example.com", password=PASSWORD)
    for _ in range(4):
        login(client, "pat@example.com", "wrong")
    assert login(client, "pat@example.com", PASSWORD).status_code == 302
    client.logout()
    for _ in range(4):
        login(client, "pat@example.com", "wrong")
    assert login(client, "pat@example.com", PASSWORD).status_code == 302


def test_signup_is_rate_limited_per_ip(client):
    for i in range(10):
        client.post(reverse("signup"), {"email": f"x{i}@example.com"}, REMOTE_ADDR="203.0.113.9")
    resp = client.post(reverse("signup"), {"email": "y@example.com"}, REMOTE_ADDR="203.0.113.9")
    assert resp.status_code == 429
    assert client.post(reverse("signup"), {"email": "z@example.com"}, REMOTE_ADDR="198.51.100.1").status_code == 200
    assert client.get(reverse("signup"), REMOTE_ADDR="203.0.113.9").status_code == 200  # only POSTs count


def test_password_reset_is_rate_limited_per_ip(client, mailoutbox):
    factories.user(email="pat@example.com")
    for _ in range(5):
        client.post(reverse("password_reset"), {"email": "pat@example.com"}, REMOTE_ADDR="203.0.113.9")
    resp = client.post(reverse("password_reset"), {"email": "pat@example.com"}, REMOTE_ADDR="203.0.113.9")
    assert resp.status_code == 429
    assert len(mailoutbox) == 5


@pytest.mark.parametrize(
    "count,forwarded,expected",
    [
        (0, "1.1.1.1", "10.0.0.2"),  # no proxy trusted: the socket address
        (1, "1.1.1.1", "1.1.1.1"),  # one proxy: the address it appended
        (1, "6.6.6.6, 1.1.1.1", "1.1.1.1"),  # a forged entry on the left is ignored
        (2, "1.1.1.1, 9.9.9.9", "1.1.1.1"),
        (2, "", "10.0.0.2"),  # fewer hops than proxies: fall back to the socket
    ],
)
def test_client_ip_trusts_only_the_configured_proxies(settings, count, forwarded, expected):
    settings.TRUSTED_PROXY_COUNT = count
    request = RequestFactory().get("/", REMOTE_ADDR="10.0.0.2", HTTP_X_FORWARDED_FOR=forwarded)
    assert client_ip(request) == expected


# 2. Admin two-factor sign-in


@pytest.fixture
def staff():
    user = User.objects.create_user(email="admin@example.com", password=PASSWORD, is_staff=True, is_superuser=True)
    out = StringIO()
    call_command("setup_admin_2fa", "admin@example.com", stdout=out)
    return user, out.getvalue()


def admin_login(client, otp_token):
    data = {"username": "admin@example.com", "password": PASSWORD, "otp_token": otp_token}
    return client.post(ADMIN + "login/?next=" + ADMIN, data, REMOTE_ADDR="203.0.113.5")


def test_admin_password_alone_is_not_enough(client, staff):
    resp = admin_login(client, otp_token="")
    assert resp.status_code == 200
    assert client.get(ADMIN).status_code == 302  # still sent to the login page


def test_admin_with_authenticator_code(client, staff):
    device = TOTPDevice.objects.get(user=staff[0])
    resp = admin_login(client, otp_token=str(totp(device.bin_key)).zfill(6))
    assert resp.status_code == 302
    assert client.get(ADMIN).status_code == 200


def test_admin_wrong_code_is_refused(client, staff):
    assert admin_login(client, otp_token="000000").status_code == 200
    assert admin_login(client, otp_token="not-a-code").status_code == 200
    assert client.get(ADMIN).status_code == 302


def test_admin_login_page_asks_for_a_code(client):
    html = client.get(ADMIN + "login/").content.decode()
    assert 'name="otp_token"' in html and "backup codes" in html


def test_admin_with_backup_code_which_works_once(client, staff):
    code = StaticToken.objects.filter(device__user=staff[0]).first().token
    assert admin_login(client, otp_token=code).status_code == 302
    client.logout()
    assert admin_login(client, otp_token=code).status_code == 200


def test_setup_command_prints_key_and_backup_codes(staff):
    out = staff[1]
    assert "Setup key:" in out and "otpauth://totp/" in out
    assert out.count("\n  ") >= 11  # key line + 10 backup codes
    assert StaticToken.objects.filter(device__user=staff[0]).count() == 10


def test_setup_command_refuses_non_staff():
    factories.user(email="pat@example.com")
    with pytest.raises(CommandError, match="not staff"):
        call_command("setup_admin_2fa", "pat@example.com", stdout=StringIO())


# 3. Secret admin URL


def test_admin_is_not_at_the_default_path(client):
    assert client.get("/admin/").status_code == 404
    assert client.get(ADMIN).status_code == 302


def test_production_requires_admin_url(monkeypatch):
    import importlib

    import config.settings as s

    monkeypatch.setenv("ADMIN_URL", "")
    monkeypatch.setenv("DJANGO_DEBUG", "0")
    from django.core.exceptions import ImproperlyConfigured

    with pytest.raises(ImproperlyConfigured, match="ADMIN_URL"):
        importlib.reload(s)
    monkeypatch.setenv("ADMIN_URL", "secret-admin")
    importlib.reload(s)


# 4. Security headers


@pytest.mark.parametrize("url", ["/", "/login/", "/signup/", ADMIN + "login/"])
def test_csp_and_permissions_policy_on_every_page(client, url):
    resp = client.get(url)
    csp = resp.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "style-src 'self'" in csp and "'unsafe-inline'" not in csp
    assert "frame-ancestors 'none'" in csp
    assert "https://checkout.stripe.com" in csp  # the subscribe form redirects there
    assert "camera=()" in resp.headers["Permissions-Policy"]


@override_settings(CONTENT_SECURITY_POLICY="default-src 'none'")
def test_csp_comes_from_settings(client):
    assert client.get("/").headers["Content-Security-Policy"] == "default-src 'none'"
