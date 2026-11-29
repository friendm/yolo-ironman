from __future__ import annotations

import csv
import json
from datetime import date

from permits import cli
from permits.models import FIELDS, Permit


def test_fetch_writes_csv_and_jsonl(tmp_path, monkeypatch):
    calls = {}

    def fake_fetch(source, since=None, until=None, limit=None):
        calls.update(source=source.key, since=since, until=until)
        yield Permit(
            source=source.key,
            jurisdiction=source.jurisdiction,
            record_id="BB-1",
            opened_date=date(2026, 1, 5),
            raw={"RecordID": "BB-1"},
        )

    monkeypatch.setattr(cli.arcgis, "fetch", fake_fetch)
    code = cli.main(
        [
            "fetch",
            "atlanta_arcgis",
            "--since",
            "2026-01-01",
            "--until",
            "2026-01-31",
            "--out",
            str(tmp_path),
        ]
    )
    assert code == 0
    assert calls == {
        "source": "atlanta_arcgis",
        "since": date(2026, 1, 1),
        "until": date(2026, 1, 31),
    }

    stem = tmp_path / "atlanta_arcgis_2026-01-01_2026-01-31"
    rows = list(csv.DictReader(stem.with_suffix(".csv").open()))
    assert list(rows[0]) == FIELDS
    assert rows[0]["record_id"] == "BB-1" and rows[0]["opened_date"] == "2026-01-05"
    line = json.loads(stem.with_suffix(".jsonl").read_text().splitlines()[0])
    assert line["raw"] == {"RecordID": "BB-1"}


def test_since_after_until_is_rejected(tmp_path):
    assert (
        cli.main(
            [
                "fetch",
                "atlanta_accela",
                "--since",
                "2026-02-01",
                "--until",
                "2026-01-01",
                "--out",
                str(tmp_path),
            ]
        )
        == 2
    )


def test_all_is_only_for_arcgis(tmp_path):
    assert cli.main(["fetch", "atlanta_accela", "--all", "--out", str(tmp_path)]) == 2
