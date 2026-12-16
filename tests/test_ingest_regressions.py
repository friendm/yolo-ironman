import math
from datetime import date

import pytest

from permits.models import Permit as Scraped
from records import ingest
from records.models import Contractor, Permit

pytestmark = pytest.mark.django_db


def scraped(record_id="C-1", contractor="Alpha Builders LLC", **kw):
    return Scraped(
        source="collin_socrata",
        jurisdiction="Collin County, TX",
        record_id=record_id,
        contractor=contractor,
        opened_date=date(2026, 12, 1),
        **kw,
    )


def test_a_record_reassigned_within_one_batch_leaves_the_old_contractor_at_zero():
    # Collin's feed lists the same permit twice with different contractors. The first contractor
    # ends the batch with no permits: its count must be 0, not NULL.
    assert ingest.merge([scraped(contractor="Alpha Builders LLC"), scraped(contractor="Beta Homes Inc")]) == (2, 1)
    counts = dict(Contractor.objects.values_list("name", "permit_count"))
    assert counts == {"Alpha Builders": 0, "Beta Homes": 1} or sorted(counts.values()) == [0, 1]
    assert Permit.objects.get().contractor.permit_count == 1


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_nan_or_infinite_job_value_is_stored_as_unknown(bad):
    # Mecklenburg's ArcGIS layer sends NaN for some valuations.
    ingest.merge([scraped(job_value=bad)])
    assert Permit.objects.get().job_value is None


def test_robots_disallowed_sources_are_left_out_of_the_daily_run():
    from permits.sources import ROBOTS_DISALLOWED, SOURCES, daily_sources

    assert set(SOURCES) >= ROBOTS_DISALLOWED  # still defined, so a manual run explains the refusal
    assert not ROBOTS_DISALLOWED & set(daily_sources())
