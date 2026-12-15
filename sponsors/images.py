"""Sponsor images (a logo or a product photo): checked, cleaned and stored, then served by the site itself.

Every upload is decoded and re-encoded with Pillow: only real JPEG, PNG or WebP pictures get through, camera
metadata (EXIF, GPS) is dropped, and the stored file is at most MAX_SIDE pixels on its longest side. Files go
to the default storage (a Railway / S3-compatible bucket in production) under a random name, and are served
through `sponsors:image`, so the bucket can stay private and links in sent emails never expire."""

from __future__ import annotations

import io
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.urls import reverse
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse decompression bombs before decoding them
MIN_SIDE = 80
MAX_SIDE = 600
FORMATS = {"JPEG", "PNG", "WEBP"}
ACCEPT = "image/jpeg,image/png,image/webp"


def enabled() -> bool:
    """Uploads need durable storage: a bucket in production (Railway's disk is wiped on each deploy)."""
    return bool(settings.SPONSOR_IMAGES_ENABLED)


def clean(upload) -> ContentFile:
    """Validate an uploaded file and return a cleaned copy, ready to assign to Sponsor.image."""
    if upload.size > MAX_BYTES:
        raise ValidationError("Use an image under 5 MB.")
    try:
        with Image.open(upload) as probe:
            kind = probe.format
            width, height = probe.size
            probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError("That file isn't an image we can use. Upload a JPEG, PNG or WebP.") from exc
    if kind not in FORMATS:
        raise ValidationError("Upload a JPEG, PNG or WebP image.")
    if width * height > MAX_PIXELS:
        raise ValidationError("That image is too large. Use one under 40 megapixels.")
    if min(width, height) < MIN_SIDE:
        raise ValidationError(f"Use an image at least {MIN_SIDE} pixels on each side.")
    upload.seek(0)
    with Image.open(upload) as img:
        img = ImageOps.exif_transpose(img)  # phone photos: apply the rotation, then the EXIF is dropped
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        out = io.BytesIO()
        if alpha:  # logos with transparency stay PNG
            img.convert("RGBA").save(out, "PNG", optimize=True)
            ext = "png"
        else:
            img.convert("RGB").save(out, "JPEG", quality=85, optimize=True, progressive=True)
            ext = "jpg"
    return ContentFile(out.getvalue(), name=f"{uuid.uuid4().hex}.{ext}")


def url(sponsor, absolute: bool = True) -> str | None:
    if not sponsor or not sponsor.image:
        return None
    path = reverse("sponsors:image", args=[sponsor.pk, sponsor.image.name.rsplit("/", 1)[-1]])
    return settings.SITE_URL + path if absolute else path
