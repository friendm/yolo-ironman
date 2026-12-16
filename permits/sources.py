"""The permit sources this project knows how to fetch, keyed by the name the CLI takes."""

from __future__ import annotations

import dataclasses
from collections.abc import Container, Iterator
from datetime import date
from urllib.parse import urlsplit

from . import accela, arcgis, ckan, csvfile, odata, pdfreports, socrata, xlsxreports
from .accela import AccelaSource
from .arcgis import ArcGISSource, FieldMap
from .ckan import CkanSource
from .csvfile import CsvSource
from .models import Permit
from .odata import ODataSource
from .pdfreports import PdfReportSource
from .socrata import SocrataSource
from .xlsxreports import XlsxReportSource

ATLANTA_ARCGIS = ArcGISSource(
    key="atlanta_arcgis",
    jurisdiction="City of Atlanta, GA",
    # "Building_Permit_latest", the layer behind the city's Building Permit Tracker.
    # It holds permits opened 2022-09-20 through 2026-01-29 and has not been updated since,
    # so it is a historical backfill; current permits come from atlanta_accela.
    layer_url=(
        "https://services5.arcgis.com/5RxyIIJ9boPdptdo/arcgis/rest/services/Building_Permit_latest/FeatureServer/0"
    ),
    fields=FieldMap(
        record_id="RecordID",
        record_type="TypeCombo",
        status="Status_1",
        opened_date="Opend",
        status_date="StatusDate",
        address="Address",
        name="Name",
        job_value="JobValue",
        parcel="PARCEL",
        latitude="DisplayY",
        longitude="DisplayX",
        url="ACA_Link",
    ),
    date_field="Opend",
)

ATLANTA_ACCELA = AccelaSource(
    key="atlanta_accela",
    jurisdiction="City of Atlanta, GA",
    agency="ATLANTA_GA",
    # The search grid has no contractor; each record's page names its Licensed Professional.
    detail_pages=True,
    detail_skip_words=("License", "Arborist", "Open Record", "Zoning Verification", "Complaint", "Garage Sale"),
)

# Gwinnett's General Search has no date fields, so the fetch searches each commercial permit
# type and pages back (results are newest first) until it passes --since. Its grid has no address;
# each record's detail page gives the project location, and a Licensed Professional when one is set.
GWINNETT_ACCELA = AccelaSource(
    key="gwinnett_accela",
    jurisdiction="Gwinnett County (unincorporated), GA",
    agency="GWINNETT",
    supports_date_range=False,
    detail_pages=True,
    permit_types=(
        "Building/Commercial/NA/NA",  # "Building": commercial building permits
        "Building/Commercial Development Permit/NA/NA",  # land development with improvements
        "Building/Commercial/Tenant Change/NA",  # certificate of occupancy for a new tenant
    ),
)

# Cobb (cobbca.cobbcounty.org redirects here) requires signing in to search Building records.
COBB_ACCELA = AccelaSource(
    key="cobb_accela",
    jurisdiction="Cobb County (unincorporated), GA",
    agency="COBBCO",
)

# Alpharetta's open-data permit layers, rebuilt daily from its Cityworks system. Each row is one
# permit's "issue permit" step, so the layers hold issued permits; ACTUAL_END_DATE is the issue date.
# (Its PublicAccess portal, permits.alpharetta.ga.us, refuses connections from cloud networks.)
_ALPHARETTA = "https://alphagis.alpharetta.ga.us/arcgis/rest/services/OpenData/OpenData_PCE_Full/FeatureServer"
ALPHARETTA_ARCGIS = ArcGISSource(
    key="alpharetta_arcgis",
    jurisdiction="City of Alpharetta, GA",
    layer_url=f"{_ALPHARETTA}/1",  # Commercial Permits
    extra_layer_urls=(f"{_ALPHARETTA}/3", f"{_ALPHARETTA}/2"),  # Residential, Land Disturbance
    fields=FieldMap(
        record_id="CASE_NUMBER",
        record_type="CASE_TYPE_DESC",
        status="RESULT_DISPLAY",
        opened_date="DATE_ENTERED",
        status_date="ACTUAL_END_DATE",
        address="Location",
        name="CASE_NAME",
    ),
    date_field="ACTUAL_END_DATE",
    order_field="CA_OBJECT_ID",
)

# Johns Creek's "Building Permits Issued" layer on ArcGIS Online, updated daily from its EnerGov system.
# It has issue dates only, no application dates. (The EnerGov portal's permit search returns nothing
# without signing in.)
JOHNSCREEK_ARCGIS = ArcGISSource(
    key="johnscreek_arcgis",
    jurisdiction="City of Johns Creek, GA",
    layer_url=(
        "https://services1.arcgis.com/bqfNVPUK3HOnCFmA/arcgis/rest/services/Building_Permits_Issued/FeatureServer/0"
    ),
    fields=FieldMap(
        record_id="JobID",
        record_type=("JobTypeDescription", "JobTypeDescription_Original"),
        status=("JobStatus", "JobStatus_original"),
        status_date="ISSUE_DATE",
        address="JobAddress",
        parcel="AddrLocationID",
    ),
    date_field="ISSUE_DATE",
    order_field="OBJECTID",
    # Trade permits come with no type; their numbers say what they are (e.g. MECH-26-0767).
    type_by_prefix=(
        ("MECH", "Mechanical"),
        ("PLMB", "Plumbing"),
        ("ELCT", "Electrical"),
        ("FIRE", "Fire"),
        ("DEMO", "Demolition"),
        ("RET", "Retaining Wall"),
        ("REV", "Revision"),
        ("BLDB", "Residential - Block Permit"),
        ("BLDR", "Residential"),
        ("BLDC", "Commercial"),
    ),
)

# Gwinnett's weekly "Building Permits Issued" PDFs: every building permit the county issued that week,
# residential and commercial, with contractor, estimated cost and parcel. Posted about a week late.
GWINNETT_PDF = PdfReportSource(
    key="gwinnett_pdf",
    jurisdiction="Gwinnett County (unincorporated), GA",
    index_url=(
        "https://www.gwinnettcounty.com/government/departments/planning-development/building-services/"
        "building-permits-issued/"
    ),
    link_pattern=r"/documents/d/gwinnett-county/[^\"]*permits-issued",
    report_format="gwinnett",
)

# DeKalb's monthly "Permits Issued" PDFs for unincorporated DeKalb: permit number, address, issue date,
# structure and work type, square footage, declared value and contractor. Posted 4-6 weeks after the
# month ends, so the ingest looks back 75 days. Owner names are dropped.
DEKALB_PDF = PdfReportSource(
    key="dekalb_pdf",
    jurisdiction="DeKalb County (unincorporated), GA",
    index_url="https://dekalbcountyga.gov/planning-and-sustainability/issued-building-permits",
    link_pattern=r"/sites/default/files/[^\"]*[Pp]ermits%20[Ii]ssued[^\"]*\.pdf",
    report_format="dekalb",
    min_lookback_days=75,
    newest_first=False,
)

# DeKalb's live permit applications (Hansen) on the county GIS server: every application in unincorporated
# DeKalb, updated through the day, with work type, status, issue date and declared value. Its contact is the
# contractor only when primaryContactType is "2"; owners' and applicants' names are dropped, and project
# names (often the owner's surname) aren't requested. Numbers match the monthly PDFs, so the two merge.
DEKALB_ARCGIS = ArcGISSource(
    key="dekalb_arcgis",
    jurisdiction="DeKalb County (unincorporated), GA",
    layer_url="https://dcgis.dekalbcountyga.gov/mapping/rest/services/Building_Permit_Applications/MapServer/0",
    fields=FieldMap(
        record_id="applicationNumber",
        record_type="WorkTypeDescription",
        status="statusDescription",
        opened_date="addedDateTime",
        status_date="issuedDateTime",
        address="locationLine1",
        description="OccupancyTypeDescription",
        job_value=("declaredValuation", "calculatedValuation"),
        contractor="primaryContactName",
        contractor_phone="primaryContactPhone",
    ),
    # addedDateTime is when the application was created (numbers run in its order); applicationDateTime
    # and lastModifiedDateTime move when old records are touched, which would resurface years-old permits.
    date_field="addedDateTime",
    order_field="OBJECTID",
    out_fields=(
        "OBJECTID",
        "applicationNumber",
        "WorkTypeDescription",
        "statusDescription",
        "addedDateTime",
        "issuedDateTime",
        "locationLine1",
        "OccupancyTypeDescription",
        "declaredValuation",
        "calculatedValuation",
        "squareFootage",
        "primaryContactType",
        "primaryContactName",
        "primaryContactPhone",
    ),
    contractor_when=("primaryContactType", ("2",)),
    min_lookback_days=3,
)

# Fayette's "Permits Issued (Detailed)" PDFs for unincorporated Fayette: a month-to-date report re-posted
# every week, then monthly ones. Permit number, address, issue date, contractor and phone, valuation, square
# footage. Owners' names are dropped, and so is the contractor when it's the owner (owner-builders).
FAYETTE_PDF = PdfReportSource(
    key="fayette_pdf",
    jurisdiction="Fayette County (unincorporated), GA",
    index_url="https://fayettecountyga.gov/departments/building_safety/building_permits_issued.php",
    link_pattern=r"Permits ?Issued[^\"]*\.pdf",
    report_format="fayette",
    min_lookback_days=21,
)

# Douglas's monthly "Building Permits with Permit Square Footage" PDFs: every permit issued in the month with
# type, status, description, address, valuation, parcel, subdivision, contractor and phone. Posted on the
# 1st for the month before, so the ingest looks back 45 days. (The page's other two reports are summaries.)
DOUGLAS_PDF = PdfReportSource(
    key="douglas_pdf",
    jurisdiction="Douglas County (unincorporated), GA",
    index_url="https://douglascountyga.gov/941/Monthly-Building-Reports",
    link_pattern=r"/DocumentCenter/View/\d+",
    link_text_pattern=r"Square Footage",
    report_format="douglas",
    min_lookback_days=45,
)

SOURCES: dict[str, ArcGISSource | AccelaSource | PdfReportSource | SocrataSource] = {
    s.key: s
    for s in (
        ATLANTA_ARCGIS,
        ATLANTA_ACCELA,
        GWINNETT_ACCELA,
        COBB_ACCELA,
        ALPHARETTA_ARCGIS,
        JOHNSCREEK_ARCGIS,
        GWINNETT_PDF,
        DEKALB_PDF,
        DEKALB_ARCGIS,
        FAYETTE_PDF,
        DOUGLAS_PDF,
    )
}

# National sources live in sources_us.py; imported here (below the Atlanta ones) so there's one registry.
from .sources_us import ACCELA_SOURCES as _US_ACCELA  # noqa: E402
from .sources_us import ARCGIS_SOURCES as _US_ARCGIS  # noqa: E402
from .sources_us import CKAN_SOURCES as _US_CKAN  # noqa: E402
from .sources_us import CSV_SOURCES as _US_CSV  # noqa: E402
from .sources_us import ODATA_SOURCES as _US_ODATA  # noqa: E402
from .sources_us import SOCRATA_SOURCES as _US_SOCRATA  # noqa: E402
from .sources_us import XLSX_SOURCES as _US_XLSX  # noqa: E402

for _s in (*_US_SOCRATA, *_US_ARCGIS, *_US_ACCELA, *_US_CKAN, *_US_CSV, *_US_XLSX, *_US_ODATA):
    assert _s.key not in SOURCES, _s.key
    SOURCES[_s.key] = _s


# Sources the daily ingest skips: atlanta_arcgis is historical, cobb_accela needs a login, and the rest are
# disallowed by the site's robots.txt for every bot (checked December 2026: /api/ on the CKAN portals,
# /customcf/ in St. Louis). PoliteSession refuses them anyway; skipping them keeps the daily run quiet.
ROBOTS_DISALLOWED = {"boston_ckan", "pittsburgh_ckan", "sanantonio_ckan", "sanjose_ckan", "stlouis_csv"}
NOT_DAILY = {"atlanta_arcgis", "cobb_accela", *ROBOTS_DISALLOWED}


def daily_sources() -> list[str]:
    return sorted(k for k in SOURCES if k not in NOT_DAILY)


def host_of(source) -> str:
    """The website a source's scraper talks to, e.g. 'services1.arcgis.com'. The parallel ingest never runs
    two sources on the same host at once, so each site still sees one polite request at a time from us."""
    for f in dataclasses.fields(source):
        value = getattr(source, f.name)
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            return urlsplit(value).netloc.lower()
    for name in ("host", "domain"):
        value = getattr(source, name, "")
        if value:
            return (urlsplit(value).netloc or value).lower()
    return source.key


def state_of(jurisdiction: str) -> str:
    """'City of Tampa, FL' -> 'FL'; a bare 'MD' (a regional source's default) -> 'MD'."""
    if "," in jurisdiction:
        return jurisdiction.rsplit(",", 1)[-1].strip()
    return jurisdiction if len(jurisdiction) == 2 and jurisdiction.isupper() else ""


Source = (
    ArcGISSource
    | AccelaSource
    | PdfReportSource
    | SocrataSource
    | CkanSource
    | CsvSource
    | XlsxReportSource
    | ODataSource
)


def kind(source: Source) -> str:
    kinds = {AccelaSource: "accela", ArcGISSource: "arcgis", PdfReportSource: "pdf", SocrataSource: "socrata"}
    return {**kinds, CkanSource: "ckan", CsvSource: "csv", XlsxReportSource: "xlsx", ODataSource: "odata"}[type(source)]


def fetch(
    source: Source, since: date | None, until: date | None, limit: int | None = None, known: Container[str] = ()
) -> Iterator[Permit]:
    """Run whichever scraper the source needs. ArcGIS and Socrata sources accept no dates (everything)."""
    if isinstance(source, ArcGISSource):
        return arcgis.fetch(source, since, until, limit=limit)
    if isinstance(source, SocrataSource):
        return socrata.fetch(source, since, until, limit=limit)
    if isinstance(source, ODataSource):
        return odata.fetch(source, since, until, limit=limit)
    if since is None or until is None:
        raise ValueError(f"{source.key} needs a date range")
    if isinstance(source, AccelaSource):
        return accela.fetch(source, since, until, limit=limit, known=known)
    if isinstance(source, CkanSource):
        return ckan.fetch(source, since, until, limit=limit)
    if isinstance(source, CsvSource):
        return csvfile.fetch(source, since, until, limit=limit)
    if isinstance(source, XlsxReportSource):
        return xlsxreports.fetch(source, since, until, limit=limit)
    return pdfreports.fetch(source, since, until, limit=limit)
