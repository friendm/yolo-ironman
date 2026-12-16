"""Areas whose sources are blocked (robots.txt, a login) are never offered on the site."""

import pytest

from digests.models import jurisdiction_choices
from permits import metros
from records.models import Permit

pytestmark = pytest.mark.django_db

BLOCKED = ["City of Boston, MA", "City of Pittsburgh, PA", "City of San Jose, CA", "Cobb County (unincorporated), GA"]


def listed():
    return {value for _group, options in jurisdiction_choices() for value, _label in options}


def test_blocked_areas_arent_offered_even_with_old_rows():
    # Rows left from before a site blocked us don't put it back on the site.
    Permit.objects.create(jurisdiction="City of Boston, MA", record_id="B-1", source="boston_ckan")
    areas = listed()
    assert not areas.intersection(BLOCKED)
    assert "City of Cambridge, MA" in areas  # Boston metro's other sources still work
    assert "City of Atlanta, GA" in areas  # atlanta_arcgis is off, but atlanta_accela covers it


def test_metros_with_only_blocked_sources_arent_sold_or_counted(client):
    keys = {k for k, _name in metros.choices()}
    assert {"pittsburgh", "san-antonio", "san-jose", "st-louis"}.isdisjoint(keys)
    assert {"boston", "atlanta"} <= keys
    assert "pittsburgh" in metros.METROS  # an existing subscriber's metro still resolves
    assert metros.metro_of("City of Pittsburgh, PA") is None


def test_blocked_area_pages_are_gone_from_the_site(client):
    Permit.objects.create(jurisdiction="City of Pittsburgh, PA", record_id="P-1", source="pittsburgh_ckan")
    assert client.get("/permits/pa/city-of-pittsburgh/").status_code == 404
    assert "city-of-pittsburgh" not in client.get("/permits/").content.decode()
    assert "city-of-pittsburgh" not in client.get("/sitemap.xml").content.decode()
    signup = client.get("/free/").content.decode()
    assert "City of Pittsburgh" not in signup and "City of Cambridge" in signup
