from __future__ import annotations

import csv
from datetime import date

import pytest
from django.core.management import call_command
from django.urls import reverse

from accounts.models import User
from marketing.models import Prospect
from marketing.outreach import email_for, sample_url
from records.models import Contractor, Permit

pytestmark = pytest.mark.django_db
ATL = "City of Atlanta, GA"


def setup_permits():
    gc = Contractor.objects.create(state="GA", match_key="CP", name="Clearpath Demolition", phone="(404) 555-0123")
    for i in range(4):
        Permit.objects.create(
            jurisdiction=ATL,
            record_id=f"D{i}",
            source="x",
            record_type="Residential Demolition",
            status_date=date.today(),
            address=f"{100 + i} WILLOW BEND DR",
            job_value=20000,
            contractor=gc,
        )
    Permit.objects.create(
        jurisdiction=ATL, record_id="H1", source="x", record_type="Residential - HVAC", status_date=date.today()
    )


def prospect(**kw):
    defaults = dict(
        company="Peach Roll-Off",
        contact_name="Dana Smith",
        email="dana@peach.example",
        area=ATL,
        targets=["demolition"],
    )
    return Prospect.objects.create(**{**defaults, **kw})


def path(url):
    return "/" + url.split("://", 1)[1].split("/", 1)[1]


def test_sample_page_counts_views_and_credits_the_signup(client):
    setup_permits()
    p = prospect()
    page = client.get(path(sample_url(p))).content.decode()
    assert "Prepared for Peach Roll-Off" in page and "4 demolition permits" in page
    assert "100 WILLOW BEND DR" in page and "Clearpath Demolition" in page
    assert "555-0123" not in page and "noindex" in page and "H1" not in page
    p.refresh_from_db()
    assert (p.sample_views, p.status) == (1, Prospect.VIEWED)

    client.post(reverse("free_signup"), {"email": "dana@peach.example", "area": ATL, "targets": ["demolition"]})
    p.refresh_from_db()
    assert p.status == Prospect.SIGNED_UP and p.signed_up_user == User.objects.get(email="dana@peach.example")
    assert client.get("/sample/forged/").status_code == 404


def test_staff_previews_dont_count(client):
    p = prospect()
    client.force_login(User.objects.create_user(email="me@example.com", is_staff=True))
    client.get(path(sample_url(p)))
    p.refresh_from_db()
    assert p.sample_views == 0 and p.status == Prospect.NEW


def test_email_has_real_numbers_examples_and_the_sample_link():
    setup_permits()
    p = prospect()
    mail = email_for(p)
    assert mail["subject"] == "4 demolition permits in City of Atlanta in the last 14 days"
    assert "Hi Dana," in mail["body"] and "WILLOW BEND DR" in mail["body"] and "/sample/" in mail["body"]
    assert "contractor Clearpath Demolition" in mail["body"]


def test_import_and_export_commands(tmp_path):
    setup_permits()
    src = tmp_path / "p.csv"
    src.write_text(
        "company,contact_name,email,area,targets\n"
        f'Peach Roll-Off,Dana Smith,dana@peach.example,"{ATL}",demolition\n'
        f'No Leads Co,Sam,sam@none.example,"{ATL}",pools\n'
        f'Bad Row,,x@y.example,"{ATL}",not_a_type\n'
        f'Peach Roll-Off,Dana Smith,dana@peach.example,"{ATL}",demolition\n'
    )
    call_command("import_prospects", str(src), "--source", "google maps")
    assert Prospect.objects.count() == 2 and Prospect.objects.get(company="Peach Roll-Off").source == "google maps"

    out = tmp_path / "out.csv"
    call_command("export_outreach", "-o", str(out), "--mark-contacted")
    rows = list(csv.DictReader(out.open()))
    assert [r["email"] for r in rows] == ["dana@peach.example"]  # no recent pool permits: left out
    assert rows[0]["first_name"] == "Dana" and "/sample/" in rows[0]["sample_url"]
    assert Prospect.objects.get(company="Peach Roll-Off").status == Prospect.CONTACTED
    assert Prospect.objects.get(company="No Leads Co").status == Prospect.NEW
