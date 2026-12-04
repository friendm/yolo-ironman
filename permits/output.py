"""Write permits to CSV (normalized fields) and JSON Lines (normalized fields plus the raw record)."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from pathlib import Path

from .models import FIELDS, Permit
from .privacy import scrub


class PartialOutput(Exception):
    """The fetch failed after some permits were written; they are kept in `.partial` files."""

    def __init__(self, cause: BaseException, count: int, paths: tuple[Path, Path]):
        super().__init__(str(cause))
        self.cause = cause
        self.count = count
        self.paths = paths


def write(permits: Iterable[Permit], out_dir: Path, stem: str) -> tuple[Path, Path, int]:
    """Write to `<stem>.csv.partial` / `.jsonl.partial`, renaming them once the fetch finishes.

    If the fetch fails before anything is written, the partial files are removed and the error
    propagates. If it fails later, they are kept and PartialOutput is raised."""
    out_dir.mkdir(parents=True, exist_ok=True)
    final = (out_dir / f"{stem}.csv", out_dir / f"{stem}.jsonl")
    partial = tuple(p.with_name(p.name + ".partial") for p in final)
    count = 0
    try:
        with (
            partial[0].open("w", newline="", encoding="utf-8") as cf,
            partial[1].open("w", encoding="utf-8") as jf,
        ):
            writer = csv.DictWriter(cf, fieldnames=FIELDS)
            writer.writeheader()
            for permit in permits:
                row = permit.row()
                writer.writerow(row)
                jf.write(json.dumps({**row, "raw": scrub(permit.raw)}, default=str, ensure_ascii=False) + "\n")
                count += 1
                if count % 100 == 0:
                    cf.flush()
                    jf.flush()
    except Exception as exc:
        if count == 0:
            for path in partial:
                path.unlink(missing_ok=True)
            raise
        raise PartialOutput(exc, count, partial) from exc  # type: ignore[arg-type]
    for src, dst in zip(partial, final, strict=True):
        src.replace(dst)
    return final[0], final[1], count
