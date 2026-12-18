"""Logos and license photos: checked, cleaned and stored, then served by the site itself (a copy of New Pulls'
sponsors/images.py, since TradesBio deploys only its own folder).

Every upload is decoded and re-encoded with Pillow: only real JPEG, PNG or WebP pictures get through, camera
metadata (EXIF, GPS) is dropped, and the stored file is at most MAX_SIDE pixels on its longest side. Files go
to the default storage (a Railway / S3-compatible bucket in production) under a random name, and are served
through `bio:license_photo`, so the bucket can stay private."""

from __future__ import annotations

import io
import logging
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse decompression bombs before decoding them
MIN_SIDE = 200
MAX_SIDE = 1600  # big enough to read the small print on a license card
FORMATS = {"JPEG", "PNG", "WEBP"}
ACCEPT = "image/jpeg,image/png,image/webp"


def enabled() -> bool:
    """Uploads need durable storage: a bucket in production (Railway's disk is wiped on each deploy)."""
    return bool(settings.LICENSE_PHOTOS_ENABLED)


LOGO_MIN_SIDE = 100  # small logos are fine: they're shown in a 92-pixel circle
LOGO_MAX_SIDE = 512


def clean(upload, min_side: int = MIN_SIDE, max_side: int = MAX_SIDE) -> ContentFile:
    """Validate an uploaded file and return a cleaned copy, ready to assign to Page.license_photo or Page.logo."""
    if upload.size > MAX_BYTES:
        raise ValidationError("Use a photo under 5 MB.")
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
    if min(width, height) < min_side:
        raise ValidationError(f"Use an image at least {min_side} pixels on each side.")
    upload.seek(0)
    with Image.open(upload) as img:
        img = ImageOps.exif_transpose(img)  # phone photos: apply the rotation, then the EXIF is dropped
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
        out = io.BytesIO()
        if alpha:  # a logo or scan with a see-through background stays PNG
            img.convert("RGBA").save(out, "PNG", optimize=True)
            ext = "png"
        else:
            img.convert("RGB").save(out, "JPEG", quality=85, optimize=True, progressive=True)
            ext = "jpg"
    return ContentFile(out.getvalue(), name=f"{uuid.uuid4().hex}.{ext}")


def delete(field_file) -> None:
    """Remove a stored photo. Best effort: a file left behind is harmless (the page no longer points to it)."""
    if field_file:
        try:
            field_file.storage.delete(field_file.name)
        except Exception:
            log.warning("couldn't delete old image %s", field_file.name, exc_info=True)
