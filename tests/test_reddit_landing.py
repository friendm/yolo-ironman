import re

import pytest
from django.urls import reverse

from accounts.social import PREFILL_KEY
from records.models import Permit

from . import factories

pytestmark = pytest.mark.django_db

AREA = "City of Atlanta, GA"


@pytest.fixture
def atlanta(monkeypatch):
    import digests.models

    monkeypatch.setattr(digests.models, "metro_area_choices", lambda: [("Atlanta", [(AREA, "City of Atlanta")])])
    factories.permit(
        "RD-1",
        jurisdiction=AREA,
        record_type="Residential New",
        address="1234 Maple Ridge Ct",
        job_value=450000,
    )


def test_landing_shows_the_signup_form_prefilled_and_real_permits(client, atlanta):
    resp = client.get(reverse("marketing:reddit") + "?area=City+of+Atlanta%2C+GA&target=new_homes&utm_source=reddit")
    html = resp.content.decode()
    assert resp.status_code == 200
    assert '<meta name="robots" content="noindex">' in html
    assert f'action="{reverse("free_signup")}"' in html
    assert re.search(r'<input[^>]*value="new_homes"[^>]*checked', html)
    assert re.search(r'<option value="City of Atlanta, GA" selected>', html)
    assert "New homes leads</span> in City of Atlanta: every new permit" in html
    assert "Maple Ridge Ct" in html and "1234" not in html  # street, never the house number
    assert "$450,000" in html
    assert client.session[PREFILL_KEY] == {"area": AREA, "targets": ["new_homes"]}
    assert client.session["attribution"]["utm_source"] == "reddit"


def test_landing_ignores_unknown_areas_and_lead_types(client, atlanta):
    resp = client.get(reverse("marketing:reddit") + "?area=Nowhere%2C+ZZ&target=bogus")
    assert resp.status_code == 200
    assert "building permit</span> in City of Atlanta, in your inbox every Monday" in resp.content.decode()
    assert client.session[PREFILL_KEY] == {"area": AREA, "targets": []}  # falls back to Atlanta


def test_signing_up_from_the_landing_page_works(client, atlanta, mailoutbox):
    client.get(reverse("marketing:reddit") + "?utm_source=reddit&utm_campaign=general-atlanta")
    resp = client.post(reverse("free_signup"), {"email": "sub@example.com", "area": AREA, "targets": ["new_homes"]})
    assert resp.status_code == 200 and len(mailoutbox) == 1
    from accounts.models import User

    assert User.objects.get(email="sub@example.com").digest.jurisdictions == [AREA]


def test_no_permits_yet_still_shows_the_form(client, monkeypatch):
    import digests.models

    monkeypatch.setattr(digests.models, "metro_area_choices", lambda: [("Atlanta", [(AREA, "City of Atlanta")])])
    Permit.objects.all().delete()
    html = client.get(reverse("marketing:reddit")).content.decode()
    assert "Get the free weekly digest" in html and "Real permits" not in html


def test_landing_shows_five_permits_with_contractor_name_and_license_never_a_phone(client, monkeypatch):
    import digests.models
    from records.models import Contractor

    monkeypatch.setattr(digests.models, "metro_area_choices", lambda: [("Atlanta", [(AREA, "City of Atlanta")])])
    gc = Contractor.objects.create(
        state="GA", match_key="SUMMIT", name="Summit Ridge Homes", phone="(770) 555-0142", license_number="RBQA001234"
    )
    for i in range(8):
        factories.permit(
            f"FIVE-{i}",
            jurisdiction=AREA,
            record_type="Residential New",
            address=f"{100 + i} Oak St",
            contractor=gc if i % 2 else None,
        )
    html = client.get(reverse("marketing:reddit")).content.decode()
    table = html[html.index("<tbody>") : html.index("</tbody>")]
    assert table.count("<tr>") == 5
    assert table.count("Summit Ridge Homes") == 4  # the permits with a contractor come first
    assert "License RBQA001234" in table
    assert "555-0142" not in html and "(770)" not in html  # no phone numbers on a public page
    assert not re.search(r"\b1\d\d Oak St", html)  # no house numbers
