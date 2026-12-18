from __future__ import annotations

import pytest
from django.urls import reverse

from accounts.models import User

pytestmark = pytest.mark.django_db


def test_terms_page_uses_legal_settings(client, settings):
    settings.LEGAL_NAME = "Acme Leads LLC"
    settings.LEGAL_STATE = "Georgia"
    settings.PRIVACY_CONTACT_EMAIL = "legal@example.com"
    page = client.get(reverse("marketing:terms")).content.decode()
    assert "Terms of service" in page
    assert "Acme Leads LLC" in page
    assert "laws of the State of Georgia" in page
    assert "legal@example.com" in page
    assert "Do Not Call" in page


def test_terms_leaves_out_governing_law_and_off_features(client, settings):
    settings.LEGAL_STATE = ""
    settings.PRO_ENABLED = False
    settings.ADVERTISE_ENABLED = False
    page = client.get(reverse("marketing:terms")).content.decode()
    assert "Governing law" not in page
    assert "Pro subscriptions" not in page
    assert "Sponsor" not in page


def test_terms_covers_pro_when_on(client, settings):
    settings.PRO_ENABLED = True
    page = client.get(reverse("marketing:terms")).content.decode()
    assert "renews automatically" in page.lower()


def test_footer_links_terms_and_data_note(client):
    page = client.get("/").content.decode()
    assert reverse("marketing:terms") in page
    assert "may be incomplete or out of date" in page


def test_signup_forms_show_consent(client):
    terms = reverse("marketing:terms")
    for name in ("free_signup", "marketing:reddit"):
        page = client.get(reverse(name)).content.decode()
        assert "you agree to the" in page and terms in page, name


def test_subscribe_discloses_auto_renewal(client, settings):
    settings.PRO_ENABLED = True
    client.force_login(User.objects.create_user(email="r@example.com", password="x-long-pass-123"))
    page = client.get(reverse("billing:subscribe")).content.decode()
    assert "Renews automatically every month" in page
    assert reverse("marketing:terms") in page


def test_privacy_page_has_state_rights_and_children(client):
    page = client.get(reverse("marketing:privacy")).content.decode()
    assert "Your state privacy rights" in page
    assert "under 13" in page
    assert reverse("marketing:terms") in page
