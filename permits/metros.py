"""Metro areas: the unit Pro is sold by. Each source belongs to exactly one metro, so every permit has one.

Groupings follow the Census metro areas (CBSAs): Gwinnett and DeKalb are in Atlanta, Cambridge in Boston,
Arlington and the Maryland suburbs in Washington, Mesa and Maricopa County in Phoenix, and so on."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Metro:
    key: str
    name: str
    sources: tuple[str, ...]
    # What a regional source covers, for listings before its rows (which name each town) are loaded.
    covers: str = ""


METROS: dict[str, Metro] = {
    m.key: m
    for m in (
        Metro(
            "atlanta",
            "Atlanta",
            (
                "atlanta_accela",
                "alpharetta_arcgis",
                "johnscreek_arcgis",
                "gwinnett_accela",
                "gwinnett_pdf",
                "dekalb_pdf",
                "dekalb_arcgis",
                "fayette_pdf",
                "douglas_pdf",
            ),
        ),
        Metro("austin", "Austin", ("austin_socrata",)),
        Metro(
            "baltimore",
            "Baltimore",
            ("baltimore_region_arcgis",),
            "Baltimore City and the surrounding Maryland counties",
        ),
        Metro(
            "boston",
            "Boston",
            (
                "boston_ckan",
                "cambridge_alteration_socrata",
                "cambridge_demolition_socrata",
                "cambridge_newconstruction_socrata",
                "cambridge_shortform_socrata",
            ),
        ),
        Metro(
            "charlotte",
            "Charlotte",
            ("mecklenburg_arcgis",),
            "City of Charlotte and Mecklenburg County's towns (Cornelius, Davidson, Huntersville, Matthews, "
            "Mint Hill, Pineville)",
        ),
        Metro("chicago", "Chicago", ("chicago_socrata", "cookcounty_socrata")),
        Metro("cincinnati", "Cincinnati", ("cincinnati_socrata",)),
        Metro("cleveland", "Cleveland", ("cleveland_arcgis",)),
        Metro("columbus", "Columbus", ("columbus_arcgis",)),
        Metro("dallas", "Dallas–Fort Worth", ("dallas_socrata", "fortworth_arcgis", "collin_socrata")),
        Metro("denver", "Denver", ("denver_arcgis",)),
        Metro("detroit", "Detroit", ("detroit_arcgis",)),
        Metro("hartford", "Hartford", ("hartford_arcgis",)),
        Metro("houston", "Houston", ("houston_xlsx",)),
        Metro("inland-empire", "Riverside–San Bernardino", ("corona_socrata",)),
        Metro("kansas-city", "Kansas City", ("overlandpark_arcgis",)),
        Metro("las-vegas", "Las Vegas", ("lasvegas_arcgis",)),
        Metro("los-angeles", "Los Angeles", ("la_socrata",)),
        Metro("louisville", "Louisville", ("louisville_arcgis",)),
        Metro("miami", "Miami", ("miami_arcgis", "miamidade_arcgis")),
        Metro("milwaukee", "Milwaukee", ("milwaukee_accela",)),
        Metro("minneapolis", "Minneapolis–St. Paul", ("minneapolis_arcgis",)),
        Metro("nashville", "Nashville", ("nashville_arcgis",)),
        Metro("new-orleans", "New Orleans", ("neworleans_socrata",)),
        Metro("new-york", "New York", ("nyc_socrata",)),
        Metro("orlando", "Orlando", ("orlando_socrata",)),
        Metro("philadelphia", "Philadelphia", ("philadelphia_arcgis",)),
        Metro("phoenix", "Phoenix", ("phoenix_csv", "mesa_socrata", "maricopa_arcgis")),
        Metro("pittsburgh", "Pittsburgh", ("pittsburgh_ckan",)),
        Metro("raleigh", "Raleigh", ("wake_arcgis",)),
        Metro("sacramento", "Sacramento", ("sacramento_arcgis",)),
        Metro("san-antonio", "San Antonio", ("sanantonio_ckan",)),
        Metro("san-diego", "San Diego", ("sandiego_csv", "sandiegocounty_socrata")),
        Metro("san-francisco", "San Francisco Bay Area", ("sf_socrata", "marin_socrata")),
        Metro("san-jose", "San Jose", ("sanjose_ckan",)),
        Metro("seattle", "Seattle", ("seattle_socrata", "everett_socrata", "pierce_socrata")),
        Metro("st-louis", "St. Louis", ("stlouis_csv",)),
        Metro("tampa", "Tampa Bay", ("tampa_accela", "hillsborough_arcgis")),
        Metro("virginia-beach", "Hampton Roads", ("norfolk_socrata",)),
        Metro(
            "washington",
            "Washington, DC",
            (
                "dc_arcgis",
                "arlington_odata",
                "montgomerymd_commercial_socrata",
                "montgomerymd_residential_socrata",
                "princegeorges_socrata",
            ),
        ),
    )
}

METRO_OF_SOURCE: dict[str, str] = {s: m.key for m in METROS.values() for s in m.sources}


def offered() -> dict[str, Metro]:
    """The metros we can actually deliver: those with at least one source the daily ingest runs. A metro
    whose only sources are blocked (robots.txt, a login) isn't listed or sold. METROS keeps them all, so an
    existing subscriber's metro still resolves."""
    from .sources import daily_sources

    daily = set(daily_sources())
    return {k: m for k, m in METROS.items() if daily.intersection(m.sources)}


def choices() -> list[tuple[str, str]]:
    return sorted(((m.key, m.name) for m in offered().values()), key=lambda c: c[1])


def name(key: str | None) -> str:
    m = METROS.get(key or "")
    return m.name if m else ""


def _jurisdiction_map() -> dict[str, str]:
    """Jurisdiction name -> metro key: each source's own jurisdiction, plus the names regional sources
    put on their rows (e.g. 'City of Charlotte, NC'), which only the database knows."""
    from records.models import Permit

    from .sources import SOURCES, daily_sources

    daily = set(daily_sources())  # only areas we can still fetch
    mapping = {}
    for key, metro in METRO_OF_SOURCE.items():
        src = SOURCES.get(key)
        if key in daily and src is not None and not getattr(src, "jurisdiction_field", None):
            mapping[src.jurisdiction] = metro
    # order_by(): with Permit's default ordering, DISTINCT would run over every row (see jurisdiction_choices).
    for jurisdiction, source in Permit.objects.order_by().values_list("jurisdiction", "source").distinct():
        if source in METRO_OF_SOURCE and source in daily:
            mapping.setdefault(jurisdiction, METRO_OF_SOURCE[source])
    return mapping


def jurisdiction_map() -> dict[str, str]:
    from django.core.cache import cache

    mapping = cache.get("metros:jurisdictions")
    if mapping is None:
        mapping = _jurisdiction_map()
        cache.set("metros:jurisdictions", mapping, 3600)
    return mapping


def metro_of(jurisdiction: str) -> str | None:
    return jurisdiction_map().get(jurisdiction)


def jurisdictions_in(key: str) -> list[str]:
    return sorted(j for j, m in jurisdiction_map().items() if m == key)


def guess(jurisdictions) -> str | None:
    """The metro most of these areas are in: the default metro on the Pro checkout page."""
    counts: dict[str, int] = {}
    for j in jurisdictions or ():
        m = metro_of(j)
        if m:
            counts[m] = counts.get(m, 0) + 1
    return max(counts, key=counts.get) if counts else None
