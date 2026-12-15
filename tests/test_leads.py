from __future__ import annotations

import pytest

from permits.leads import DEMOLITION, INTERIOR, NEW_CONSTRUCTION, REMODEL, ROOFING, dumpster_job


@pytest.mark.parametrize(
    ("record_type", "description", "kind"),
    [
        ("Residential Demolition", "Demolish house", DEMOLITION),
        ("Single Family - Detatched", "Complete Building; Use: Single Family House", NEW_CONSTRUCTION),
        ("Residential New", "3 bedrooms", NEW_CONSTRUCTION),
        ("Residential Express", "Reroof, tear off shingles", ROOFING),
        ("Alterations (Non-Res), Interior Finish", "Spec Space Complete", INTERIOR),
        ("Residential Addition", "Primary suite addition", REMODEL),
        ("Residential - Plumbing", "Cap demo drain", None),  # trade permit, whatever the description says
        ("Impact Fees - Fees", "New single-family residence", None),
        ("", "Electrical Only; Use: Single Family House", None),
        ("Business Licenses", None, None),
    ],
)
def test_dumpster_jobs(record_type, description, kind):
    assert dumpster_job(record_type, description) == kind


@pytest.mark.parametrize(
    ("record_type", "description", "expected"),
    [
        ("Single Family - Detatched", "Complete Building; Use: Single Family House", ["job_site", "new_homes"]),
        ("Multi Family New", "48 units", ["job_site", "new_commercial"]),
        ("Commercial Alteration", "Restaurant interior finish", ["job_site", "commercial_buildouts"]),
        ("Residential Addition", "Primary suite", ["job_site", "residential_remodels"]),
        ("Residential Demolition", "Demolish house", ["job_site", "demolition"]),
        ("Residential Express", "Reroof, tear off", ["job_site", "roofing"]),
        ("Residential Pool", "In-ground pool", ["job_site", "residential_remodels", "pools"]),
        ("Residential - HVAC", "Replace furnace", ["hvac"]),
        ("Fire Repair, Sign, Above Ground Pool, Mech", "Plumbing and Gas; Use: Single Family House", ["plumbing"]),
        ("Fire Repair, Sign, Above Ground Pool, Mech", "Mechanical Only; Use: Commercial", ["hvac"]),
        ("Commercial - Fire Sprinkler", "Relocate heads", ["fire_safety"]),
        ("Commercial - Low Voltage", "Cabling", ["low_voltage"]),
        ("Wall Signs", "Channel letters", ["signs"]),
        ("Land Development (land disturbance)", None, ["site_work"]),
        ("Residential Alteration", "Upgrading the kitchen", ["job_site", "residential_remodels"]),
        ("Temporary Power", "Temp pole for new house", ["job_site", "temp_power"]),
        ("Business Licenses", None, []),
    ],
)
def test_targets(record_type, description, expected):
    from permits.leads import targets_for

    assert targets_for(record_type, description) == expected


def test_work_label_reads_catch_all_types_from_the_description():
    from permits.leads import work_label

    assert work_label("Fire Repair, Sign, Above Ground Pool, Mech", "Mechanical Only; Use: Single Family") == (
        "Mechanical Only"
    )
    assert work_label("Residential New", "anything") == "Residential New"
    assert work_label(None) == ""


def test_work_and_detail_does_not_repeat_the_label():
    from permits.leads import work_and_detail

    assert work_and_detail("Fire Repair, Sign, Above Ground Pool, Mech", "Plumbing and Gas; Use: House") == (
        "Plumbing and Gas",
        "Use: House",
    )
    assert work_and_detail("", "Electrical Only; Use: House") == ("Electrical Only", "Use: House")
    assert work_and_detail("Residential New", "3 bed home") == ("Residential New", "3 bed home")


def test_short_kinds_read_naturally():
    from permits.leads import short_kinds

    assert short_kinds(["new_homes", "demolition"]) == "new home and demolition"
    assert short_kinds(["pools"]) == "pool"
    assert short_kinds([]) == "building"
