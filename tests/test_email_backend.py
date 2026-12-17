import base64
import json
from unittest import mock

import pytest
import requests
from django.core import mail
from django.core.mail import EmailMultiAlternatives, send_mail
from django.urls import reverse

from accounts.models import User
from config.email import API_URL, ResendError

RESEND = "config.email.ResendEmailBackend"


class FakeResponse:
    def __init__(self, status=200, text='{"id": "abc"}'):
        self.status_code, self.text = status, text


@pytest.fixture
def resend(settings):
    settings.EMAIL_BACKEND = RESEND
    settings.RESEND_API_KEY = "re_test_key"
    settings.DEFAULT_FROM_EMAIL = "New Pulls <digest@newpulls.com>"
    with mock.patch("requests.Session.post", return_value=FakeResponse()) as post:
        yield post


def test_plain_email_goes_to_the_resend_api(resend):
    assert send_mail("Hello", "Body text", None, ["a@example.com"]) == 1
    url = resend.call_args.args[0]
    sent = resend.call_args.kwargs["json"]
    assert url == API_URL
    assert sent == {
        "from": "New Pulls <digest@newpulls.com>",
        "to": ["a@example.com"],
        "subject": "Hello",
        "text": "Body text",
    }
    assert resend.call_args.kwargs["timeout"] == 10


def test_html_alternative_headers_and_attachments(resend):
    msg = EmailMultiAlternatives(
        "Digest",
        "plain",
        "Sender <s@newpulls.com>",
        ["Pat Example <p@example.com>"],
        bcc=["b@example.com"],
        reply_to=["r@example.com"],
        headers={"List-Unsubscribe": "<https://newpulls.com/u/x/>"},
    )
    msg.attach_alternative("<p>html</p>", "text/html")
    msg.attach("leads.csv", "a,b\n", "text/csv")
    msg.send()
    sent = resend.call_args.kwargs["json"]
    assert sent["to"] == ["Pat Example <p@example.com>"]
    assert sent["text"] == "plain" and sent["html"] == "<p>html</p>"
    assert sent["bcc"] == ["b@example.com"] and sent["reply_to"] == ["r@example.com"]
    assert sent["headers"] == {"List-Unsubscribe": "<https://newpulls.com/u/x/>"}
    assert sent["attachments"] == [
        {"filename": "leads.csv", "content": base64.b64encode(b"a,b\n").decode(), "content_type": "text/csv"}
    ]
    json.dumps(sent)  # everything is JSON-serializable


def test_api_key_is_sent_as_a_bearer_token(settings):
    settings.EMAIL_BACKEND = RESEND
    settings.RESEND_API_KEY = "re_test_key"
    seen = {}

    def fake_post(self, url, **kw):
        seen["auth"] = self.headers["Authorization"]
        return FakeResponse()

    with mock.patch("requests.Session.post", fake_post):
        send_mail("Hi", "x", "a@newpulls.com", ["b@example.com"])
    assert seen["auth"] == "Bearer re_test_key"


def test_an_api_error_raises_unless_fail_silently(resend):
    resend.return_value = FakeResponse(422, '{"message": "domain not verified"}')
    with pytest.raises(ResendError, match="422"):
        send_mail("Hi", "x", None, ["a@example.com"])
    assert send_mail("Hi", "x", None, ["a@example.com"], fail_silently=True) == 0


def test_a_network_timeout_raises(resend):
    resend.side_effect = requests.Timeout("too slow")
    with pytest.raises(requests.Timeout):
        send_mail("Hi", "x", None, ["a@example.com"])


@pytest.mark.django_db
def test_a_failed_confirmation_email_doesnt_crash_signup(client, settings, caplog):
    """The email is sent after the response, so a failure is logged (and goes to Sentry), not shown."""
    settings.EMAIL_BACKEND = RESEND
    settings.RESEND_API_KEY = "re_test_key"
    form = {"email": "new@example.com", "area": "City of Atlanta, GA", "targets": ["new_homes"]}
    with mock.patch("requests.Session.post", side_effect=requests.ConnectionError("down")):
        response = client.post(reverse("free_signup"), form)
    assert response.status_code == 200
    assert "sign-up email to user" in caplog.text and "failed" in caplog.text
    assert User.objects.filter(email="new@example.com").exists()  # kept; resubmitting resends

    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    response = client.post(reverse("free_signup"), form)
    assert response.status_code == 200
    assert len(mail.outbox) == 1 and "Confirm" in mail.outbox[0].subject


def test_settings_pick_resend_when_its_key_is_set():
    import subprocess
    import sys

    code = "import config.settings as s; print(s.EMAIL_BACKEND, s.EMAIL_TIMEOUT)"
    env = {"DJANGO_DEBUG": "1", "RESEND_API_KEY": "re_x", "EMAIL_HOST": "smtp.resend.com", "PATH": ""}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip()
    assert out == f"{RESEND} 10"


def test_resend_key_ignores_pasted_quotes_and_spaces(monkeypatch):
    import importlib

    import config.settings as s

    monkeypatch.setenv("RESEND_API_KEY", ' "re_abc123" \n')
    try:
        assert importlib.reload(s).RESEND_API_KEY == "re_abc123"
    finally:
        monkeypatch.delenv("RESEND_API_KEY")
        importlib.reload(s)


@pytest.mark.django_db
def test_confirmation_email_has_a_branded_html_version(client, settings):
    settings.SITE_URL = "https://newpulls.com"
    settings.MAILING_ADDRESS = "123 Main St, Atlanta, GA"
    form = {"email": "new@example.com", "area": "City of Atlanta, GA", "targets": ["new_homes"]}
    client.post(reverse("free_signup"), form)
    msg = mail.outbox[0]
    html = msg.alternatives[0][0]
    assert msg.alternatives[0][1] == "text/html"
    assert "/free/confirm/" in msg.body and "/free/confirm/" in html
    assert "City of Atlanta, GA" in html and "https://newpulls.com/static/logo.png" in html
    assert "123 Main St, Atlanta, GA" in html
    assert "<script" not in html
