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
