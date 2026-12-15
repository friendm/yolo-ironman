"""schema.org structured data (JSON-LD) for public pages: what each page is, for search engines.

Pages pass `jsonld` (from `render`) to the base template, which writes it in a
<script type="application/ld+json"> block. That type is data, not code: browsers don't run it, so the
Content-Security-Policy (no inline scripts) doesn't apply to it.
"""

from __future__ import annotations

import json

from django.conf import settings
from django.utils.safestring import mark_safe


def absolute(path: str) -> str:
    return path if path.startswith("http") else settings.SITE_URL + path


def publisher() -> dict:
    return {"@type": "Organization", "name": settings.SITE_NAME, "url": settings.SITE_URL + "/"}


def breadcrumbs(items: list[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": absolute(url)}
            for i, (name, url) in enumerate(items, start=1)
        ],
    }


def to_jsonld(*nodes: dict) -> str:
    """Serialize nodes as one @graph, safe to embed in HTML (no '</script>' can close the block early)."""
    data = {"@context": "https://schema.org", "@graph": [n for n in nodes if n]}
    text = json.dumps(data, ensure_ascii=False, default=str)
    return mark_safe(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))  # noqa: S308
