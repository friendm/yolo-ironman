from __future__ import annotations

import pytest

from permits import output
from permits.accela import LoginRequired
from permits.models import Permit


def permits_then_fail(n):
    for i in range(n):
        yield Permit(source="s", jurisdiction="J", record_id=f"R{i}")
    raise LoginRequired("sign in")


def test_success_renames_partial_files(tmp_path):
    permits = [Permit(source="s", jurisdiction="J", record_id="R1")]
    csv_path, jsonl_path, count = output.write(permits, tmp_path, "x")
    assert count == 1 and csv_path.exists() and jsonl_path.exists()
    assert not list(tmp_path.glob("*.partial"))


def test_failure_before_any_permit_leaves_no_files(tmp_path):
    with pytest.raises(LoginRequired):
        output.write(permits_then_fail(0), tmp_path, "x")
    assert not list(tmp_path.iterdir())


def test_failure_midway_keeps_partial_files(tmp_path):
    with pytest.raises(output.PartialOutput) as info:
        output.write(permits_then_fail(2), tmp_path, "x")
    assert info.value.count == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "x.csv.partial",
        "x.jsonl.partial",
    ]
