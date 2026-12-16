import re

import pytest

from marketing.coverage import coverage_map
from marketing.us_map import STATES

pytestmark = pytest.mark.django_db


def test_every_state_and_dc_has_an_outline():
    assert len(STATES) == 51 and "DC" in STATES and "PR" not in STATES
    assert all(path.startswith("M") for _name, path in STATES.values())


def test_covered_states_are_the_ones_with_offered_areas():
    data = coverage_map()
    covered = {s["code"] for s in data["covered"]}
    assert {"GA", "TX", "CA", "NY", "MA"} <= covered
    assert "MO" not in covered  # St. Louis, its only source, is blocked by robots.txt
    assert data["state_count"] == len(covered)
    ga = next(s for s in data["covered"] if s["code"] == "GA")
    assert ga["areas"] >= 5 and ga["url"] == "/permits/#georgia"


def test_home_page_shows_the_map(client):
    html = client.get("/").content.decode()
    data = coverage_map()
    assert f"Live in {data['state_count']} states" in html
    assert html.count('class="st on"') == data["state_count"]
    assert 'href="/permits/#georgia"' in html and 'aria-label="Georgia: ' in html
    assert "coverage-map.js" in html
    assert not re.search(r'aria-label="Missouri', html)


def test_index_has_an_anchor_per_state(client):
    assert 'id="georgia"' in client.get("/permits/").content.decode()
