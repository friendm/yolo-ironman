from __future__ import annotations

import pytest

from permits.models import Permit as Scraped
from permits.privacy import scrub
from records import ingest
from records.models import Permit


@pytest.mark.parametrize(
    ("raw", "kept"),
    [
        (
            {
                "permitNbr": "X",
                "permitHolderName": "Jane Doe",
                "propertyOwnerName": "Doe Trust",
                "contractorName": "CBG",
            },
            {"permitNbr", "contractorName"},
        ),
        (
            {"Number": "1", "Owner": "CARLOS A", "Owner Address": "PO BOX 1", "Contractor": "X", "Cont Phone": "602"},
            {"Number", "Contractor", "Cont Phone"},
        ),
        (
            {
                "owner_name": "J",
                "owner_phone": "1",
                "owner_email": "a@b.c",
                "owner_occupied": True,
                "permit_number": "R1",
            },
            {"owner_occupied", "permit_number"},
        ),
        (
            {
                "applicant_first_name": "N",
                "applicant_last_name": "M",
                "applicant_business_name": "MALCON",
                "applicant_license": "6",
                "owner_business_name": "ACME LLC",
            },
            {"applicant_business_name", "applicant_license", "owner_business_name"},
        ),
        (
            {"contractor_full_name": "Pat", "contractor_phone": "512", "contractor_company_name": "On-Call"},
            {"contractor_full_name", "contractor_phone", "contractor_company_name"},
        ),
    ],
)
def test_scrub_drops_private_individuals_and_keeps_businesses(raw, kept):
    assert set(scrub(raw)) == kept


def test_scrub_drops_owner_and_applicant_contacts_only():
    raw = {
        "contact_1_type": "OWNER",
        "contact_1_name": "JOHN SMITH",
        "contact_1_zipcode": "60601",
        "contact_2_type": "CONTRACTOR-GENERAL CONTRACTOR",
        "contact_2_name": "BIG GC LLC",
    }
    assert scrub(raw) == {
        "contact_1_type": "OWNER",
        "contact_2_type": "CONTRACTOR-GENERAL CONTRACTOR",
        "contact_2_name": "BIG GC LLC",
    }


@pytest.mark.django_db
def test_ingest_stores_scrubbed_raw_but_keeps_the_extracted_contractor():
    p = Scraped(
        source="arlington_odata",
        jurisdiction="Arlington County, VA",
        record_id="B1",
        contractor="CBG Building",
        raw={"permitNbr": "B1", "propertyOwnerName": "Jane Doe", "contractorName": "CBG Building"},
    )
    ingest.merge([p])
    stored = Permit.objects.get()
    assert "propertyOwnerName" not in stored.raw and stored.contractor.name == "CBG Building"
    # A later copy can't bring the owner back.
    ingest.merge([Scraped(source="x", jurisdiction="Arlington County, VA", record_id="B1", raw={"ownerName": "J"})])
    assert "ownerName" not in Permit.objects.get().raw


def test_people_are_not_used_as_permit_names():
    from permits import arcgis
    from permits.sources import SOURCES

    dc = arcgis.to_permit(SOURCES["dc_arcgis"], {"PERMIT_ID": "D1", "PERMIT_APPLICANT": "JANE DOE"})
    lv = arcgis.to_permit(SOURCES["lasvegas_arcgis"], {"APNO": "L1", "APPLICANT": "DOE FAMILY TRUST"})
    assert dc.name is None and lv.name is None
