import pytest
from allauth.core import context
from allauth.socialaccount.adapter import get_adapter
from allauth.socialaccount.internal.flows.login import complete_login
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory
from django.urls import reverse

from accounts.models import User
from accounts.social import PREFILL_KEY

from . import factories

pytestmark = pytest.mark.django_db

APPS = {"google": {"client_id": "g-id", "secret": "g-secret"}, "microsoft": {"client_id": "m-id", "secret": "m-secret"}}


@pytest.fixture(autouse=True)
def providers(settings):
    settings.SOCIAL_APPS = APPS
    settings.SOCIALACCOUNT_PROVIDERS = {
        "google": {"APPS": [APPS["google"]], "SCOPE": ["openid", "email"]},
        "microsoft": {"APPS": [APPS["microsoft"]], "TENANT": "common"},
    }


def make_request(session=None):
    request = RequestFactory().get("/accounts/google/login/callback/")
    SessionMiddleware(lambda r: None).process_request(request)
    MessageMiddleware(lambda r: None).process_request(request)
    request.session.update(session or {})
    request.user = AnonymousUser()
    return request


def sign_in(provider_id, data, session=None):
    request = make_request(session)
    provider = get_adapter().get_provider(request, provider_id)
    login = provider.sociallogin_from_response(request, data)
    login.state = {"process": "login"}
    with context.request_context(request):  # what allauth's middleware does for a real request
        return request, complete_login(request, login)


def google(email, verified=True, sub="g-1"):
    return "google", {"sub": sub, "email": email, "email_verified": verified, "given_name": "Pat"}


def test_new_google_user_gets_a_confirmed_account_and_the_free_pages_prefill(mailoutbox):
    prefill = {PREFILL_KEY: {"area": "City of Atlanta, GA", "targets": ["roofing"]}}
    request, resp = sign_in(*google("New@Example.com"), session=prefill)
    user = User.objects.get(email="new@example.com")
    assert user.email_confirmed_at is not None and not user.has_usable_password()
    assert user.digest.jurisdictions == ["City of Atlanta, GA"] and user.digest.targets == ["roofing"]
    assert resp.url == reverse("digests:preferences")
    # Google verified the address: no confirmation email, just the welcome (no roofing permits yet, so it says so).
    assert request.user == user and len(mailoutbox) == 1
    assert mailoutbox[0].subject.startswith("Welcome to") and "Confirm" not in mailoutbox[0].subject


def test_google_signs_in_to_my_confirmed_account_and_keeps_my_password():
    user = factories.user(email="pat@example.com")
    user.email_confirmed_at = user.date_joined
    user.save()
    request, _ = sign_in(*google("pat@example.com"))
    user.refresh_from_db()
    assert request.user == user and user.has_usable_password()
    assert user.socialaccount_set.filter(provider="google").exists()
    assert User.objects.count() == 1


def test_google_takes_over_an_unconfirmed_account_and_wipes_its_password():
    squatter = factories.user(email="pat@example.com")  # signed up with someone else's address, never confirmed
    request, _ = sign_in(*google("pat@example.com"))
    squatter.refresh_from_db()
    assert request.user == squatter and not squatter.has_usable_password()
    assert squatter.email_confirmed_at is not None


def test_unverified_google_email_doesnt_reach_an_existing_account():
    factories.user(email="pat@example.com")
    request, resp = sign_in(*google("pat@example.com", verified=False))
    assert not request.user.is_authenticated and resp.url == reverse("login")


def test_new_microsoft_user_must_confirm_their_email(mailoutbox):
    request, _ = sign_in("microsoft", {"id": "m-1", "mail": "sam@outlook.com", "givenName": "Sam"})
    user = User.objects.get(email="sam@outlook.com")
    assert request.user == user and user.email_confirmed_at is None
    assert len(mailoutbox) == 1 and "/free/confirm/" in mailoutbox[0].body


def test_microsoft_never_signs_in_to_an_existing_account():
    factories.user(email="pat@example.com")
    request, resp = sign_in("microsoft", {"id": "m-2", "userPrincipalName": "pat@example.com"})
    assert not request.user.is_authenticated and resp.url == reverse("login")
    assert User.objects.count() == 1


def test_buttons_show_only_for_configured_providers(client, settings):
    body = client.get(reverse("login")).content.decode()
    assert "Continue with Google" in body and "Continue with Microsoft" in body
    assert 'action="/accounts/google/login/?process=login' in body
    settings.SOCIAL_APPS = {}
    assert "Continue with" not in client.get(reverse("login")).content.decode()


def test_free_page_remembers_its_prefill_for_social_signup(client):
    client.get(reverse("free_signup") + "?area=City+of+Atlanta%2C+GA&target=pools")
    assert client.session[PREFILL_KEY] == {"area": "City of Atlanta, GA", "targets": ["pools"]}


def test_allauths_own_pages_defer_to_ours(client, settings):
    assert client.get("/accounts/login/?next=/account/").url == "/login/?next=/account/"
    assert client.get("/accounts/signup/").status_code == 404
    assert client.get("/accounts/password/reset/").status_code == 404
    settings.SOCIALACCOUNT_PROVIDERS = {}
    assert client.post("/accounts/google/login/").status_code == 404


def test_new_google_user_gets_the_welcome_email_with_last_weeks_permits(mailoutbox):
    factories.permit("ROOF-1", jurisdiction="City of Atlanta, GA", record_type="Residential Re-Roof")
    prefill = {PREFILL_KEY: {"area": "City of Atlanta, GA", "targets": ["roofing"]}}
    sign_in(*google("roofer@example.com"), session=prefill)
    assert len(mailoutbox) == 1 and mailoutbox[0].subject.startswith("Welcome:")
    assert "ROOF-1" in mailoutbox[0].body
