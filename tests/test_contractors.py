from __future__ import annotations

from datetime import date

import pytest

from permits.contractors import clean_phone, display_name, match_key
from permits.models import Permit as Scraped
from records import ingest
from records.models import Contractor, Permit


def test_spellings_of_one_company_share_a_key():
    keys = {
        match_key(n)
        for n in (
            "ACME BUILDERS, LLC",
            "Acme Builders LLC",
            "acme builders inc.",
            "The Acme Builders Co",
            "ACME BUILDERS L.L.C.",
        )
    }
    assert keys == {"ACME BUILDERS"}
    assert match_key("Smith & Sons Construction") == match_key("SMITH AND SONS CONSTRUCTION, INC")
    assert match_key("LLC") == "LLC"  # never strip a name down to nothing


@pytest.mark.parametrize("value", [None, "", "OWNER", "Owner/Builder", "homeowner", "N/A", " TBD ", "NO NAME"])
def test_owner_builders_and_blanks_are_not_contractors(value):
    assert match_key(value) is None and display_name(value) is None


def test_phone_numbers():
    assert clean_phone("404-909-9968") == "(404) 909-9968"
    assert clean_phone("1 (602) 619 2688") == "(602) 619-2688"
    assert clean_phone("0000000000") is None and clean_phone("555-1212") is None


@pytest.mark.django_db
def test_ingest_links_permits_to_one_contractor_per_state():
    def permit(rid, name, jurisdiction="City of Phoenix, AZ", **kw):
        return Scraped(source="phoenix_csv", jurisdiction=jurisdiction, record_id=rid, contractor=name, **kw)

    ingest.merge(
        [
            permit("1", "ACME BUILDERS, LLC", status_date=date(2026, 11, 2), contractor_phone="602-555-0100"),
            permit("2", "Acme Builders Inc", status_date=date(2026, 11, 9)),
            permit("3", "Owner"),
            permit("4", "Acme Builders", jurisdiction="City of Tampa, FL"),
        ]
    )
    az = Contractor.objects.get(state="AZ")
    assert (az.name, az.match_key, az.phone) == ("ACME BUILDERS, LLC", "ACME BUILDERS", "(602) 555-0100")
    assert (az.permit_count, az.last_permit_date) == (2, date(2026, 11, 9))
    assert Contractor.objects.filter(state="FL").count() == 1
    assert Permit.objects.get(record_id="3").contractor is None

    # A later copy of a permit that names no contractor keeps the existing link.
    ingest.merge([permit("2", None)])
    assert Permit.objects.get(record_id="2").contractor == az
