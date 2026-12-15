"""Fayette and Douglas report parsers, and DeKalb's live layer (all names here are made up)."""

from datetime import date

from permits import arcgis, pdfreports
from permits.sources import DEKALB_ARCGIS, DOUGLAS_PDF, FAYETTE_PDF, SOURCES

FAYETTE_TEXT = """\
                     Permits      Issued     (Detailed)
        From 12/1/2026 to 12/12/2026 By Department of Building Safety
   Permit #    Location Address Issue Date Owner       Phone    Contractor     Phone        Valuation  Sq. Ft
   RES Addition Covered Deck
   RADD-12-26-000001 100 SAMPLE 12/2/2026 Jane Owner 678-555-0101 Sam Builder 7705550102 $55,772.00 637
   RADD-12-26-000002 200 EXAMPLE 12/3/2026 Pat Owner  6785550103 Pat Owner   (678) 555-0103 $30,000.00  320
   Totals For RES Addition Covered Deck: 2 Permit(s)                                       $85,772.00 957
   RES New Single Family
   RNEW-11-26-000003 12/3/2026 Example Group LLC 7705550104 Lee Framer (770) 5550105 $750,000.00 5,531
   RES Disaster Assessment
   RDAR-12-26-000004 300 TEST 12/8/2026 $0.00 0
   12/14/2026 8:16:32 AM Pages 1 of 4
"""


def test_fayette_rows_drop_owners_and_owner_builders():
    start, end, records = pdfreports.parse_fayette(FAYETTE_TEXT)
    assert (start, end) == (date(2026, 12, 1), date(2026, 12, 12))
    assert [r["Permit #"] for r in records] == [
        "RADD-12-26-000001",
        "RADD-12-26-000002",
        "RNEW-11-26-000003",
        "RDAR-12-26-000004",
    ]
    first = pdfreports.fayette_to_permit(FAYETTE_PDF, records[0], "https://example.test/r.pdf")
    assert first.contractor == "Sam Builder" and first.contractor_phone == "7705550102"
    assert first.record_type == "Residential - Addition Covered Deck"
    assert first.address == "100 SAMPLE" and first.status_date == date(2026, 12, 2)
    assert first.job_value == 55772.0 and first.description == "637 sq ft"
    assert "Jane Owner" not in str(first.raw) and "678-555-0101" not in str(first.raw)
    owner_builder, no_address, blank = (pdfreports.fayette_to_permit(FAYETTE_PDF, r, "u") for r in records[1:])
    assert owner_builder.contractor is None and "Pat Owner" not in str(owner_builder.raw)
    assert no_address.address is None and no_address.contractor == "Lee Framer"
    assert no_address.record_type == "Residential - New Single Family"
    assert blank.contractor is None and blank.job_value is None


def w(text, x0, top):
    return {"text": text, "x0": x0, "x1": x0 + 5 * len(text), "top": top}


def douglas_pages():
    header = [w("Permit", 10, 140), w("Num", 42, 140), w("Contractor", 640, 140), w("Date", 350, 151)]
    words = "Date Range (inclusive): Sun Nov 01 2026 to Mon Nov 30 2026"
    period = [w(t, 10 + 30 * i, 100) for i, t in enumerate(words.split())]
    row1 = [
        w("2600001-DC", 10, 171),
        w("BLDG-RES", 67, 171),
        w("Issued", 134, 171),
        w("2026-11-10", 203, 171),
        w("New", 262, 171),
        w("house", 290, 171),
        w("100", 389, 171),
        w("Sample", 410, 171),
        w("Ln", 440, 171),
        w("$250,000.00", 461, 171),
        w("Oak", 586, 171),
        w("Kyle", 629, 171),
        w("Example", 655, 171),
        w("770", 704, 171),
        w("555", 721, 171),
        w("2,400", 752, 171),
        w("dwelling", 262, 182),
        w("Ridge", 586, 182),
        w("Example", 629, 182),
        w("Builders", 670, 182),
        w("0101", 704, 182),
        w("LLC", 629, 194),
    ]
    row2 = [
        w("2600002-DC", 10, 231),
        w("PLBG-RES", 67, 231),
        w("Completed", 134, 231),
        w("2026-11-12", 203, 231),
        w("Midland", 629, 231),
        w("Communications,", 629, 242),
        w("Inc", 629, 253),
        w("Total", 10, 280),
        w("Permits:", 35, 280),
        w("2", 74, 280),
    ]
    return [period + header + row1 + row2]


def test_douglas_reads_columns_by_position_and_keeps_the_company():
    start, end, records = pdfreports.parse_douglas(douglas_pages())
    assert (start, end) == (date(2026, 11, 1), date(2026, 11, 30))
    assert len(records) == 2
    p = pdfreports.douglas_to_permit(DOUGLAS_PDF, records[0], "u")
    assert p.record_id == "2600001-DC" and p.record_type == "Residential Building" and p.status == "Issued"
    assert p.status_date == date(2026, 11, 10) and p.address == "100 Sample Ln" and p.job_value == 250000.0
    assert p.contractor == "Example Builders LLC" and p.contractor_phone == "7705550101"
    assert p.name == "Oak Ridge" and p.description == "New house dwelling; 2,400 sq ft"
    wrapped = pdfreports.douglas_to_permit(DOUGLAS_PDF, records[1], "u")
    assert wrapped.contractor == "Midland Communications, Inc" and wrapped.record_type == "Residential Plumbing"


def test_douglas_contractor_split():
    assert (
        pdfreports.douglas_contractor("Duston Sample\nSample Mechanical Contractors") == "Sample Mechanical Contractors"
    )
    assert (
        pdfreports.douglas_contractor("Moeller Sample\nConstruction Company") == "Moeller Sample Construction Company"
    )
    assert pdfreports.douglas_contractor("TE Certified\nElectrical, Plumbing") == "TE Certified Electrical, Plumbing"
    assert pdfreports.douglas_contractor("Tammy Sample") == "Tammy Sample"


def test_report_links_can_require_link_text():
    html = """<a href="/DocumentCenter/View/3" target="_blank">November 2026 Building Report Summary by Report Code</a>
    <a href="/DocumentCenter/View/2" target="_blank">November 2026 Building Permit Summary with Permit
    Square Footage</a>"""
    assert pdfreports.report_links(DOUGLAS_PDF, html) == ["https://douglascountyga.gov/DocumentCenter/View/2"]


def test_dekalb_contact_is_a_contractor_only_for_contractor_role():
    base = {"applicationNumber": "3190001", "addedDateTime": 1797206400000, "WorkTypeDescription": "New Construction"}
    contractor = arcgis.to_permit(
        DEKALB_ARCGIS,
        {
            **base,
            "primaryContactType": "2",
            "primaryContactName": "Example Electric LLC",
            "primaryContactPhone": "(404)555-0100",
        },
    )
    assert contractor.contractor == "Example Electric LLC" and contractor.contractor_phone == "(404)555-0100"
    assert contractor.opened_date == date(2026, 12, 14)
    owner = arcgis.to_permit(
        DEKALB_ARCGIS,
        {**base, "primaryContactType": "1", "primaryContactName": "Jane Owner", "primaryContactPhone": "4045550101"},
    )
    assert owner.contractor is None and owner.contractor_phone is None
    assert "Jane Owner" not in str(owner.raw) and "4045550101" not in str(owner.raw)
    assert "applicationName" not in DEKALB_ARCGIS.out_fields  # project names often carry the owner's surname


def test_new_sources_are_registered_in_atlanta():
    from permits.metros import METRO_OF_SOURCE

    for key in ("dekalb_arcgis", "fayette_pdf", "douglas_pdf"):
        assert key in SOURCES and METRO_OF_SOURCE[key] == "atlanta"
