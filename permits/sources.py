"""The permit sources this project knows how to fetch, keyed by the name the CLI takes."""

from __future__ import annotations

from .accela import AccelaSource
from .arcgis import ArcGISSource, FieldMap

ATLANTA_ARCGIS = ArcGISSource(
    key="atlanta_arcgis",
    jurisdiction="City of Atlanta",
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
    jurisdiction="City of Atlanta",
    agency="ATLANTA_GA",
)

# Gwinnett's General Search has no date fields, so the fetch searches each commercial permit
# type and pages back (results are newest first) until it passes --since. Its grid has no address.
GWINNETT_ACCELA = AccelaSource(
    key="gwinnett_accela",
    jurisdiction="Gwinnett County (unincorporated)",
    agency="GWINNETT",
    supports_date_range=False,
    permit_types=(
        "Building/Commercial/NA/NA",  # "Building": commercial building permits
        "Building/Commercial Development Permit/NA/NA",  # land development with improvements
        "Building/Commercial/Tenant Change/NA",  # certificate of occupancy for a new tenant
    ),
)

# Cobb (cobbca.cobbcounty.org redirects here) requires signing in to search Building records.
COBB_ACCELA = AccelaSource(
    key="cobb_accela",
    jurisdiction="Cobb County (unincorporated)",
    agency="COBBCO",
)

SOURCES: dict[str, ArcGISSource | AccelaSource] = {
    s.key: s for s in (ATLANTA_ARCGIS, ATLANTA_ACCELA, GWINNETT_ACCELA, COBB_ACCELA)
}
