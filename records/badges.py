"""Ranking badges contractors can put on their own websites, linking back to their profile.

The image is live: it shows the contractor's current rank in their main area (or in their main kind of work
there) over the last 90 days, recalculated hourly. Out of the top ten it falls back to a neutral "active in"
badge, so an embed never breaks.
"""

from __future__ import annotations

import io
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import cache_page

from permits.leads import SHORT, targets_for

from .contractor_pages import contractor_url
from .leaderboard import standings
from .models import Contractor, Permit
from .narrative import pretty_name
from .public import _split

TOP = 10
CACHE_SECONDS = 3600


def badge_info(contractor: Contractor) -> dict:
    """{'rank', 'area', 'what', 'eligible'} for the contractor's main area over the last 90 days."""
    cutoff = timezone.localdate() - timedelta(days=90)
    permits = (
        Permit.objects.filter(contractor=contractor)
        .annotate(day=Coalesce("status_date", "opened_date"))
        .filter(day__gte=cutoff)
        .only("jurisdiction", "record_type", "description", "name")
    )
    areas: Counter[str] = Counter()
    kinds: Counter[str] = Counter()
    for p in permits:
        areas[p.jurisdiction] += 1
        kinds.update(t for t in targets_for(p.record_type, p.description, p.name) if t != "job_site")
    if not areas:
        return {"eligible": False, "area": "", "rank": None, "what": ""}
    area = areas.most_common(1)[0][0]
    area_name = _split(area)[0]
    for kind in (None, *(k for k, _ in kinds.most_common(1))):
        rows = standings(area, 90, kind)["rows"]
        rank = next((r["rank"] for r in rows if r["c"].pk == contractor.pk), None)
        if rank is not None and rank <= TOP and len(rows) >= 3:
            what = "Most permits pulled" if kind is None else f"{SHORT[kind].capitalize()} permits"
            return {"eligible": True, "area": area_name, "rank": rank, "what": what, "jurisdiction": area}
    return {"eligible": False, "area": area_name, "rank": None, "what": "", "jurisdiction": area}


def badge_image_url(contractor: Contractor) -> str:
    return settings.SITE_URL + reverse("badge_image", args=[contractor.pk])


def embed_html(contractor: Contractor, info: dict) -> str:
    alt = (
        f"#{info['rank']} {info['what'].lower()} in {info['area']} on {settings.SITE_NAME}"
        if info["eligible"]
        else f"{pretty_name(contractor.name)} on {settings.SITE_NAME}"
    )
    return (
        f'<a href="{settings.SITE_URL}{contractor_url(contractor)}" title="{alt}">'
        f'<img src="{badge_image_url(contractor)}" alt="{alt}" width="300" height="100"></a>'
    )


def badge_page(request, state, slug):
    pk = slug.rsplit("-", 1)[-1]
    if not pk.isdigit():
        raise Http404("No such contractor")
    contractor = get_object_or_404(Contractor, pk=int(pk))
    info = badge_info(contractor)
    return render(
        request,
        "public/badge.html",
        {
            "c": contractor,
            "display_name": pretty_name(contractor.name),
            "info": info,
            "image": reverse("badge_image", args=[contractor.pk]),
            "embed": embed_html(contractor, info),
            "profile": contractor_url(contractor),
        },
    )


@cache_page(CACHE_SECONDS)
def badge_image(request, pk):
    contractor = get_object_or_404(Contractor, pk=pk)
    info = badge_info(contractor)
    png = draw_badge(pretty_name(contractor.name), info)
    response = HttpResponse(png, content_type="image/png")
    response["Cache-Control"] = f"public, max-age={CACHE_SECONDS}"
    response["Access-Control-Allow-Origin"] = "*"
    return response


def draw_badge(name: str, info: dict) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    w, h = 600, 200
    img = Image.new("RGB", (w, h), (13, 13, 22))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, w - 3, h - 3), radius=22, outline=(124, 92, 255), width=3)

    def font(size):
        return ImageFont.load_default(size=size)

    def fit(text, size, width):
        while size > 14 and d.textlength(text, font=font(size)) > width:
            size -= 2
        while d.textlength(text, font=font(size)) > width and len(text) > 4:
            text = text[:-2].rstrip() + "…"
        return text, font(size)

    if info.get("eligible"):
        rank = f"#{info['rank']}"
        d.rounded_rectangle((26, 30, 166, 170), radius=18, fill=(124, 92, 255))
        rank_font = font(76 if len(rank) <= 2 else 60)
        tw = d.textlength(rank, font=rank_font)
        d.text((96 - tw / 2, 52), rank, font=rank_font, fill=(255, 255, 255))
        x = 190
        line1, f1 = fit(info["what"], 30, w - x - 30)
        line2, f2 = fit(info["area"], 26, w - x - 30)
        d.text((x, 34), line1, font=f1, fill=(255, 255, 255))
        d.text((x, 76), line2, font=f2, fill=(196, 181, 253))
        d.text((x, 116), "Last 90 days", font=font(20), fill=(154, 154, 176))
    else:
        x = 34
        line1, f1 = fit(name, 32, w - 2 * x)
        line2, f2 = fit(f"Pulling permits in {info.get('area') or 'their area'}", 26, w - 2 * x)
        d.text((x, 38), line1, font=f1, fill=(255, 255, 255))
        d.text((x, 86), line2, font=f2, fill=(196, 181, 253))
    brand = f"Ranked by {settings.SITE_NAME}"
    d.text((w - 30 - d.textlength(brand, font=font(18)), h - 42), brand, font=font(18), fill=(154, 154, 176))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
