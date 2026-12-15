"""Plain-English summaries for public pages, written from each page's own numbers.

Search engines (and people) value a page that says something specific: "DRB Group Georgia pulled 18 permits
in Gwinnett County in the last 90 days, mostly new homes in Snellville and Lawrenceville, up from 12." Every
sentence here is built from the page's data; the wording varies between pages (chosen by a stable hash, so
a page reads the same on every visit) so thousands of pages don't share one template sentence.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from decimal import Decimal

from permits.leads import SHORT, TARGETS

_SMALL = {"AND", "OF", "THE", "FOR", "BY", "AT", "IN", "ON", "TO"}
# Short words that are ordinary English, not acronyms: "BETA AIR" -> "Beta Air", but "DRB" stays.
_COMMON = {
    "AIR",
    "ACE",
    "ALL",
    "BAY",
    "BIG",
    "BOX",
    "CAR",
    "DAY",
    "ELM",
    "FIX",
    "GAS",
    "HOT",
    "KEY",
    "LAB",
    "MAN",
    "MAX",
    "NEW",
    "OAK",
    "ONE",
    "OUT",
    "PRO",
    "RED",
    "SEA",
    "SKY",
    "SUN",
    "TOP",
    "TWO",
    "WAY",
    "YES",
    "ZEN",
}
_KEEP_UPPER = {"LLC", "INC", "LP", "LLP", "PC", "PA", "HVAC", "USA", "II", "III", "IV", "GA", "FL", "NC", "TX"}


def pretty_name(name: str) -> str:
    """'DRB GROUP GEORGIA, LLC' -> 'DRB Group Georgia, LLC'. Names already in mixed case are left alone."""
    if not name or not name.isupper():
        return name

    def word(w: str, first: bool) -> str:
        core = re.sub(r"[^A-Z0-9]", "", w)
        short_acronym = core and len(core) <= 3 and core.isalpha() and core not in _SMALL | _COMMON
        if core in _KEEP_UPPER or short_acronym:
            return w
        if core in _SMALL and not first:
            return w.lower()
        return w[:1] + w[1:].lower() if w[:1].isalpha() else w.title()

    words = name.split(" ")
    return " ".join(word(w, i == 0) for i, w in enumerate(words))


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _pick(seed: str, options: list[str]) -> str:
    return options[int(hashlib.sha1(seed.encode()).hexdigest(), 16) % len(options)]


def _money(value) -> str:
    value = Decimal(value or 0)
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f} million"
    if value >= 10_000:
        return f"${value / 1000:,.0f},000"
    return f"${value:,.0f}"


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _kind_phrase(kinds: Counter) -> str:
    """'mostly new homes' / 'mostly HVAC and plumbing work' from target counts."""
    useful = [(k, n) for k, n in kinds.most_common() if k != "job_site"]
    if not useful:
        return ""
    top = [k for k, _ in useful[:2]]
    if len(top) == 2 and useful[1][1] < useful[0][1] / 3:
        top = top[:1]
    nouns = {"new_homes": "new homes", "pools": "pools", "signs": "signs", "roofing": "roofing jobs"}
    if all(k not in nouns for k in top):
        return "mostly " + _join([SHORT.get(k, TARGETS[k][0].lower()) for k in top]) + " work"
    return "mostly " + _join([nouns.get(k, f"{SHORT.get(k, TARGETS[k][0].lower())} work") for k in top])


def city_of(address: str) -> str:
    """'PECHAVER CT, SNELLVILLE' -> 'Snellville' (addresses that name a city after a comma)."""
    parts = [p.strip() for p in (address or "").split(",")]
    if len(parts) < 2:
        return ""
    city = re.sub(r"\s+(GA|FL|NC|TX|[A-Z]{2})?\s*\d{5}(-\d{4})?$", "", parts[1]).strip()
    return city.title() if city and not any(ch.isdigit() for ch in city) else ""


def contractor_summary(
    name: str,
    count: int,
    days: int,
    kinds: Counter,
    areas: Counter,
    cities: Counter,
    value,
    prev_count: int,
    has_history: bool = True,
) -> str:
    if not count:
        return f"{pretty_name(name)} has no building permits on record in the last {days} days."
    n = pretty_name(name)
    top_area = areas.most_common(1)[0][0].rsplit(",", 1)[0] if areas else ""
    where = f" in {top_area}" if top_area and len(areas) == 1 else (f", most in {top_area}" if top_area else "")
    places = [c for c, _ in cities.most_common(2)]
    kind = _kind_phrase(kinds)
    detail = ", ".join(x for x in (kind + (f" in {_join(places)}" if places and kind else ""),) if x)
    if not detail and places:
        detail = f"in {_join(places)}"
    verb = _pick(name, ["pulled", "was named on", "took out"])
    s = f"{n} {verb} {count} building permit{'s' if count != 1 else ''} in the last {days} days{where}"
    s += f", {detail}." if detail else "."
    if value:
        s += " " + _pick(
            name + "v",
            [
                "Declared job value came to {v}.",
                "Together they declare {v} of work.",
                "The declared value adds up to {v}.",
            ],
        ).format(v=_money(value))
    if prev_count:
        change = count - prev_count
        if change > 0:
            s += f" That's up from {prev_count} in the {days} days before."
        elif change < 0:
            s += f" That's down from {prev_count} in the {days} days before."
        else:
            s += f" That matches the {days} days before."
    elif count >= 3 and has_history:
        s += f" They had no permits here in the {days} days before, so this is new activity."
    return s


def leaderboard_summary(
    area: str, period_name: str, rows: list[dict], contractors: int, permits: int, kind: str | None
) -> str:
    if not rows:
        return f"No contractor is named on a permit in {area} in the last {period_name} yet."
    lead = rows[0]
    what = f"{SHORT.get(kind, kind)} permits" if kind else "building permits"
    s = (
        f"{pretty_name(lead['c'].name)} "
        + _pick(area + period_name, ["leads", "tops", "heads"])
        + f" {area} for {what} over the last {period_name}, with {lead['n']}."
    )
    others = [pretty_name(r["c"].name) for r in rows[1:3]]
    if others:
        s += f" {_join(others)} follow{'s' if len(others) == 1 else ''}"
        s += f" with {_join([str(r['n']) for r in rows[1:3]])}."
    if contractors > 3:
        top10 = sum(r["n"] for r in rows[:10])
        share = round(100 * top10 / permits) if permits else 0
        s += f" In all, {contractors} contractors pulled {permits} permits; the top ten account for {share}%."
    climbers = [r for r in rows[:10] if r.get("move") and r["move"] >= 3]
    if climbers:
        c = climbers[0]
        s += f" {pretty_name(c['c'].name)} climbed {c['move']} places to #{c['rank']}."
    return s


def report_summary(
    area: str,
    month_name: str,
    total: int,
    total_change,
    prev_name: str,
    kinds: list[dict],
    top: list[dict],
    biggest: list[dict],
    value,
) -> str:
    s = f"{area} issued {total} building permit{'s' if total != 1 else ''} in {month_name}"
    if total_change is not None:
        s += f", {'up' if total_change >= 0 else 'down'} {abs(total_change)}% on {prev_name}"
    s += "."
    if value:
        s += f" They declare {_money(value)} of work."
    specific = [k for k in kinds if k.get("key") != "job_site"]  # job-site services overlaps most others
    if specific:
        first = specific[0]
        s += f" {_cap(SHORT.get(first['key'], first['label']))} permits were the largest group, with {first['n']}"
        if len(specific) > 1:
            s += f", followed by {SHORT.get(specific[1]['key'], specific[1]['label'])} permits ({specific[1]['n']})"
        s += "."
    if top:
        s += f" {pretty_name(top[0]['c'].name)} was the busiest contractor, with {top[0]['n']} permits."
    if biggest:
        b = biggest[0]
        who = f" by {pretty_name(b['contractor'])}" if b.get("contractor") else ""
        job = (b["type"] or "a permit").lower()
        street = b["street"] or "an undisclosed street"
        s += f" The largest job was {job} on {street}{who}, at {_money(b['value'])}."
    return s
