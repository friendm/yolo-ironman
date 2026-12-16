"""The home page's coverage map: which states have areas we deliver, and how many."""

from __future__ import annotations

from collections import Counter

from django.core.cache import cache
from django.urls import reverse
from django.utils.text import slugify

from .us_map import STATES, VIEWBOX

CACHE_KEY = "coverage-map:v1"


def _area_counts() -> Counter[str]:
    from digests.models import jurisdiction_choices
    from permits.sources import state_of

    counts: Counter[str] = Counter()
    for _group, options in jurisdiction_choices():  # only areas a daily source delivers
        for value, _label in options:
            code = state_of(value)
            if code in STATES:
                counts[code] += 1
    return counts


def coverage_map() -> dict:
    data = cache.get(CACHE_KEY)
    if data is None:
        counts = _area_counts()
        index = reverse("public:index")
        states = []
        covered = []
        for code, (name, path) in sorted(STATES.items(), key=lambda kv: kv[1][0]):
            item = {"code": code, "name": name, "path": path, "areas": counts.get(code, 0)}
            if item["areas"]:
                item["url"] = f"{index}#{slugify(name)}"
                covered.append(item)
            states.append(item)
        # Covered states last, so their highlight outline draws on top of their neighbours.
        states.sort(key=lambda s: bool(s["areas"]))
        data = {
            "viewbox": VIEWBOX,
            "states": states,
            "covered": covered,
            "state_count": len(covered),
            "area_count": sum(counts.values()),
        }
        cache.set(CACHE_KEY, data, 3600)
    return data
