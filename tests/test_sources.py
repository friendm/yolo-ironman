from __future__ import annotations

from digests.models import STATE_NAMES
from permits.sources import SOURCES, state_of


def test_every_source_has_a_named_state():
    states = {key: state_of(source.jurisdiction) for key, source in SOURCES.items()}
    assert {k: st for k, st in states.items() if st not in STATE_NAMES} == {}


def test_state_of():
    assert state_of("City of Tampa, FL") == "FL"
    assert state_of("MD") == "MD"
    assert state_of("Somewhere") == ""
