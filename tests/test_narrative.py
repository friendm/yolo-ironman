from __future__ import annotations

from collections import Counter
from types import SimpleNamespace

import pytest

from permits.contractors import display_name
from records.narrative import city_of, contractor_summary, leaderboard_summary, pretty_name, report_summary


@pytest.mark.parametrize(
    ("raw", "pretty"),
    [
        ("DRB GROUP GEORGIA, LLC", "DRB Group Georgia, LLC"),
        ("CASTEEL HEATING & COOLING", "Casteel Heating & Cooling"),
        ("HV PLUMBING INC", "HV Plumbing INC"),
        ("SIGNATURE HOMES BY GP LLC", "Signature Homes by GP LLC"),
        ("Acme Builders", "Acme Builders"),
    ],
)
def test_pretty_name(raw, pretty):
    assert pretty_name(raw) == pretty


def test_place_values_are_not_contractors():
    assert display_name("GA, United States") is None and display_name("Atlanta, GA") is None
    assert display_name("GA PLUMBING CO") == "GA PLUMBING CO"


def test_city_of():
    assert city_of("PECHAVER CT, SNELLVILLE") == "Snellville"
    assert city_of("1950 N LYNN ST") == "" and city_of("TECHWOOD DR NW, ATLANTA GA 30318") == "Atlanta"


def test_contractor_summary_reads_naturally_and_only_claims_what_the_data_shows():
    s = contractor_summary(
        "DRB GROUP GEORGIA, LLC",
        18,
        90,
        Counter({"new_homes": 18, "job_site": 18}),
        Counter({"Gwinnett County (unincorporated), GA": 18}),
        Counter({"Snellville": 9, "Loganville": 5}),
        10_600_000,
        12,
    )
    assert "DRB Group Georgia, LLC" in s and "18 building permits in the last 90 days" in s
    assert "mostly new homes in Snellville and Loganville" in s and "$10.6 million" in s
    assert "up from 12" in s
    trades = contractor_summary(
        "X", 5, 90, Counter({"hvac": 3, "plumbing": 2}), Counter({"A, GA": 5}), Counter(), 0, 0, has_history=False
    )
    assert "mostly HVAC and plumbing work" in trades and "new activity" not in trades
    assert "new activity" in contractor_summary("X", 5, 90, Counter(), Counter({"A, GA": 5}), Counter(), 0, 0)


def test_leaderboard_and_report_summaries():
    c = lambda name: SimpleNamespace(name=name)  # noqa: E731
    rows = [
        {"c": c("ALPHA HOMES"), "n": 9, "move": 4, "rank": 1},
        {"c": c("BETA AIR"), "n": 5, "move": None, "rank": 2},
    ]
    s = leaderboard_summary("Gwinnett County", "90 days", rows, 2, 14, "new_homes")
    assert s.startswith("Alpha Homes") and "new home permits over the last 90 days, with 9" in s
    assert "Beta Air follows with 5" in s and "climbed 4 places to #1" in s
    r = report_summary(
        "Gwinnett County",
        "November 2026",
        485,
        12,
        "October",
        [
            {"key": "job_site", "label": "Job-site services", "n": 185},
            {"key": "hvac", "label": "HVAC permits", "n": 95},
            {"key": "new_homes", "label": "New homes", "n": 77},
        ],
        [{"c": c("CASTEEL HEATING & COOLING"), "n": 48}],
        [{"type": "Single Family - Detatched", "street": "TOWLER RD", "contractor": "ACME", "value": 1530933}],
        55_082_388,
    )
    assert "485 building permits in November 2026, up 12% on October" in r
    assert "HVAC permits were the largest group, with 95, followed by new home permits (77)" in r
    assert "Job-site" not in r and "$1.5 million" in r and "Casteel Heating & Cooling was the busiest" in r
