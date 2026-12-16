"""Monthly permit reports per area: what was permitted, by whom, and how it compares with the month before.

Shareable by design: each report has a 1200x630 PNG card (the size LinkedIn, X and Slack previews use).
A permit counts in the month of its issue date, or of its application date when there is no issue date.
"""

from __future__ import annotations

import calendar
import io
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Count
from django.db.models.functions import Coalesce, TruncMonth
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.cache import cache_page

from digests.models import STATE_NAMES
from permits.leads import TARGETS, targets_for, work_and_detail

from .contractor_pages import contractor_url
from .models import Permit
from .narrative import report_summary
from .public import _split, area_url, areas, street_only

CACHE_SECONDS = 6 * 3600
MONTHS_LISTED = 12


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _in_month(year: int, month: int):
    start, end = _month_bounds(year, month)
    qs = Permit.objects.annotate(day=Coalesce("status_date", "opened_date")).filter(day__gte=start, day__lte=end)
    for word in settings.DIGEST_EXCLUDE_TYPE_WORDS:
        qs = qs.exclude(record_type__icontains=word)
    return qs


def _prev(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def report_url(jurisdiction: str, year: int, month: int, card: bool = False) -> str:
    name, state = _split(jurisdiction)
    args = [state.lower() or "us", slugify(name), f"{year:04d}-{month:02d}"]
    return reverse("reports:card" if card else "reports:month", args=args)


def stats(jurisdiction: str, year: int, month: int) -> dict:
    permits = list(_in_month(year, month).filter(jurisdiction=jurisdiction).select_related("contractor"))
    py, pm = _prev(year, month)
    prev = list(_in_month(py, pm).filter(jurisdiction=jurisdiction).only("record_type", "description", "name"))
    kinds: Counter[str] = Counter()
    prev_kinds: Counter[str] = Counter()
    contractors: dict[int, dict] = {}
    value = Decimal(0)
    leads = 0
    for p in permits:
        tags = targets_for(p.record_type, p.description, p.name)
        if tags:
            leads += 1
        kinds.update(tags)
        value += p.job_value or 0
        if p.contractor_id:
            row = contractors.setdefault(p.contractor_id, {"c": p.contractor, "n": 0, "value": Decimal(0)})
            row["n"] += 1
            row["value"] += p.job_value or 0
    for p in prev:
        prev_kinds.update(targets_for(p.record_type, p.description, p.name))

    def change(now: int, before: int) -> int | None:
        return round(100 * (now - before) / before) if before else None

    top = sorted(contractors.values(), key=lambda r: (-r["n"], -r["value"]))[:10]
    biggest = sorted((p for p in permits if p.job_value), key=lambda p: -p.job_value)[:10]
    return {
        "total": len(permits),
        "leads": leads,
        "value": value,
        "prev_total": len(prev),
        "total_change": change(len(permits), len(prev)),
        "kinds": [
            {"key": k, "label": TARGETS[k][0], "n": n, "change": change(n, prev_kinds[k])}
            for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])
        ],
        "top": [{**r, "url": contractor_url(r["c"])} for r in top],
        "biggest": [
            {
                "street": street_only(p.address),
                "type": work_and_detail(p.record_type, p.description)[0],
                "value": p.job_value,
                "contractor": p.contractor.name if p.contractor else "",
                "contractor_url": contractor_url(p.contractor) if p.contractor else "",
            }
            for p in biggest
        ],
    }


def _resolve(state: str, area: str, ym: str | None = None):
    jurisdiction = areas().get((state, area))
    if jurisdiction is None:
        raise Http404("No such area")
    if ym is None:
        return jurisdiction, None, None
    try:
        year, month = (int(x) for x in ym.split("-"))
        date(year, month, 1)
    except ValueError:
        raise Http404("No such month") from None
    if date(year, month, 1) > timezone.localdate():
        raise Http404("That month hasn't happened yet")
    return jurisdiction, year, month


def months_with_data(jurisdiction: str) -> list[dict]:
    since = (timezone.localdate().replace(day=1) - timedelta(days=31 * MONTHS_LISTED)).replace(day=1)
    rows = (
        Permit.objects.filter(jurisdiction=jurisdiction)
        .annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__gte=since)
        .annotate(m=TruncMonth("day"))
        .values("m")
        .annotate(n=Count("id"))
        .order_by("-m")
    )
    return [
        {"month": r["m"], "n": r["n"], "url": report_url(jurisdiction, r["m"].year, r["m"].month)}
        for r in rows
        if r["m"]
    ]


@cache_page(CACHE_SECONDS)
def month(request, state, area, ym):
    jurisdiction, year, mon = _resolve(state, area, ym)
    data = stats(jurisdiction, year, mon)
    if not data["total"]:
        raise Http404("No permits that month")
    name, st = _split(jurisdiction)
    today = timezone.localdate()
    py, pm = _prev(year, mon)
    context = {
        **data,
        "summary": report_summary(
            name,
            date(year, mon, 1).strftime("%B %Y"),
            data["total"],
            data["total_change"],
            date(py, pm, 1).strftime("%B"),
            data["kinds"],
            data["top"],
            data["biggest"],
            data["value"],
        ),
        "jurisdiction": jurisdiction,
        "area_name": name,
        "state_name": STATE_NAMES.get(st, st),
        "month_name": date(year, mon, 1).strftime("%B %Y"),
        "partial": (year, mon) == (today.year, today.month),
        "prev_url": report_url(jurisdiction, py, pm),
        "prev_name": date(py, pm, 1).strftime("%B"),
        "area_page": area_url(jurisdiction),
        "reports_page": reverse("reports:area", args=[state, area]),
        "leaderboard_page": reverse("leaderboards:area", args=[state, area]),
        "updated": min(today, _month_bounds(year, mon)[1]),
        "card_url": settings.SITE_URL + report_url(jurisdiction, year, mon, card=True),
        "page_url": settings.SITE_URL + report_url(jurisdiction, year, mon),
        "signup_url": reverse("free_signup") + "?" + _qs(jurisdiction),
    }
    from .structured import breadcrumbs, publisher, to_jsonld

    start, end = _month_bounds(year, mon)
    context["jsonld"] = to_jsonld(
        {
            "@type": "Dataset",
            "name": f"{name} building permits, {context['month_name']}",
            "description": context["summary"],
            "url": context["page_url"],
            "temporalCoverage": f"{start.isoformat()}/{end.isoformat()}",
            "spatialCoverage": {"@type": "Place", "name": jurisdiction},
            "creator": publisher(),
            "isAccessibleForFree": True,
            "image": context["card_url"],
        },
        breadcrumbs(
            [
                ("Reports", reverse("reports:index")),
                (name, context["reports_page"]),
                (context["month_name"], report_url(jurisdiction, year, mon)),
            ]
        ),
    )
    return render(request, "public/report.html", context)


def _qs(jurisdiction: str) -> str:
    from urllib.parse import urlencode

    return urlencode({"area": jurisdiction, "utm_source": "report"})


@cache_page(CACHE_SECONDS)
def area(request, state, area):
    jurisdiction, _, _ = _resolve(state, area)
    name, st = _split(jurisdiction)
    return render(
        request,
        "public/report_area.html",
        {"area_name": name, "state_name": STATE_NAMES.get(st, st), "months": months_with_data(jurisdiction)},
    )


@cache_page(CACHE_SECONDS)
def index(request):
    month_start = timezone.localdate().replace(day=1)
    last = (month_start - timedelta(days=1)).replace(day=1)
    counts = dict(
        _in_month(last.year, last.month).values("jurisdiction").annotate(n=Count("id")).values_list("jurisdiction", "n")
    )
    rows = sorted(
        ({"area": j, "n": n, "url": report_url(j, last.year, last.month)} for j, n in counts.items() if n),
        key=lambda r: -r["n"],
    )
    return render(request, "public/reports_index.html", {"rows": rows, "month_name": last.strftime("%B %Y")})


@cache_page(CACHE_SECONDS)
def card(request, state, area, ym):
    """The share image: 1200x630 PNG."""
    jurisdiction, year, mon = _resolve(state, area, ym)
    data = stats(jurisdiction, year, mon)
    name, st = _split(jurisdiction)
    png = draw_card(
        title=f"{name}, {st}" if st else name,
        subtitle=f"Building permits · {date(year, mon, 1):%B %Y}",
        big=f"{data['total']:,}",
        change=data["total_change"],
        lines=[f"{k['label']}: {k['n']:,}" for k in data["kinds"][:4]],
        footer=f"Top contractor: {data['top'][0]['c'].name}" if data["top"] else "",
    )
    response = HttpResponse(png, content_type="image/png")
    response["Cache-Control"] = f"public, max-age={CACHE_SECONDS}"
    return response


def draw_card(title: str, subtitle: str, big: str, change: int | None, lines: list[str], footer: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    w, h = 1200, 630
    img = Image.new("RGB", (w, h), (9, 9, 15))
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for i in range(60, 0, -1):  # soft violet glow in the top right
        r = i * 9
        c = (int(70 * (1 - i / 60) + 10), int(50 * (1 - i / 60) + 8), int(150 * (1 - i / 60) + 20))
        gd.ellipse((w - 200 - r, -150 - r, w - 200 + r, -150 + r), fill=c)
    img = Image.blend(img, glow, 0.6)
    d = ImageDraw.Draw(img)

    def font(size):
        return ImageFont.load_default(size=size)

    logo = Image.open(settings.BASE_DIR / "static" / "logo.png").convert("RGBA").resize((36, 36), Image.LANCZOS)
    img.paste(logo, (60, 56), logo)
    d.text((112, 58), settings.SITE_NAME, font=font(30), fill=(237, 237, 244))
    title_size = 54
    while title_size > 34 and d.textlength(title, font=font(title_size)) > w - 120:
        title_size -= 2
    d.text((60, 140), title, font=font(title_size), fill=(255, 255, 255))
    d.text((60, 210), subtitle, font=font(30), fill=(154, 154, 176))
    d.text((60, 280), big, font=font(120), fill=(196, 181, 253))
    label_x = 60 + d.textlength(big, font=font(120)) + 24
    d.text((label_x, 330), "permits", font=font(36), fill=(237, 237, 244))
    if change is not None:
        arrow = "▲" if change >= 0 else "▼"
        colour = (74, 222, 128) if change >= 0 else (248, 113, 113)
        d.text((label_x, 378), f"{arrow} {abs(change)}% vs last month", font=font(28), fill=colour)
    col_x, col_w = 720, w - 720 - 48
    y = 290
    for line in lines:
        size = 30
        while size > 18 and d.textlength(line, font=font(size)) > col_w:
            size -= 2
        while d.textlength(line, font=font(size)) > col_w and len(line) > 4:
            line = line[:-2].rstrip() + "…"
        d.text((col_x, y), line, font=font(size), fill=(237, 237, 244))
        y += 50
    if footer:
        d.text((60, 540), footer, font=font(28), fill=(154, 154, 176))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def sitemap_entries() -> list[tuple[str, object]]:
    """The last three full months for every area with permits in them."""
    today = timezone.localdate()
    start = today.replace(day=1)
    months = []
    for _ in range(3):
        start = (start - timedelta(days=1)).replace(day=1)
        months.append((start.year, start.month))
    oldest = date(*months[-1], 1)
    rows = (
        Permit.objects.annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__gte=oldest, day__lt=today.replace(day=1))
        .annotate(m=TruncMonth("day"))
        .values("jurisdiction", "m")
        .annotate(n=Count("id"))
        .filter(n__gte=10)
    )
    return [
        (
            settings.SITE_URL + report_url(r["jurisdiction"], r["m"].year, r["m"].month),
            _month_bounds(r["m"].year, r["m"].month)[1],
        )
        for r in rows
        if r["m"]
    ]
