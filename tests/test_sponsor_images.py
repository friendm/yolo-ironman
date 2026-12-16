import io
from unittest import mock

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from digests import digest
from digests.plans import free_plan
from sponsors import images
from sponsors.models import Sponsor

from . import factories
from .test_advertise import order
from .test_billing import stripe_obj

pytestmark = pytest.mark.django_db


def picture(fmt="JPEG", size=(1200, 900), mode="RGB", exif=False, name="logo.jpg") -> SimpleUploadedFile:
    img = Image.new(mode, size, (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30))
    out = io.BytesIO()
    kw = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "PhoneMaker"  # Make
        kw["exif"] = data.tobytes()
    img.save(out, fmt, **kw)
    return SimpleUploadedFile(name, out.getvalue(), content_type=f"image/{fmt.lower()}")


def test_clean_resizes_strips_metadata_and_renames():
    cleaned = images.clean(picture(exif=True))
    assert cleaned.name.endswith(".jpg") and "logo" not in cleaned.name
    with Image.open(io.BytesIO(cleaned.read())) as img:
        assert max(img.size) == images.MAX_SIDE and not img.getexif()


def test_transparent_logos_stay_png():
    assert images.clean(picture("PNG", (300, 300), "RGBA", name="l.png")).name.endswith(".png")


@pytest.mark.parametrize(
    "upload",
    [
        SimpleUploadedFile("x.jpg", b"<svg onload=alert(1)>", content_type="image/jpeg"),
        SimpleUploadedFile("x.gif", b"GIF89a" + b"\0" * 64, content_type="image/gif"),
    ],
)
def test_clean_refuses_non_images(upload):
    with pytest.raises(ValidationError):
        images.clean(upload)


def test_clean_refuses_tiny_and_huge_files():
    with pytest.raises(ValidationError):
        images.clean(picture(size=(40, 40)))
    big = picture()
    big.size = images.MAX_BYTES + 1
    with pytest.raises(ValidationError):
        images.clean(big)


def test_order_with_image_is_stored_and_served(client, settings):
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    session = stripe_obj({"id": "cs_1", "url": "https://checkout.stripe.test/pay"})
    with mock.patch("stripe.checkout.Session.create", return_value=session):
        resp = order(client, image=picture())
    assert resp.status_code == 302
    sponsor = Sponsor.objects.get()
    assert sponsor.image.name.startswith("sponsors/") and sponsor.image_url.startswith(settings.SITE_URL)
    served = client.get(images.url(sponsor, absolute=False))
    assert served.status_code == 200 and served["Content-Type"] == "image/jpeg"
    assert "immutable" in served["Cache-Control"]
    assert client.get(reverse("sponsors:image", args=[sponsor.pk, "other.jpg"])).status_code == 404


def test_digest_email_shows_the_sponsor_image():
    sponsor = Sponsor.objects.create(
        company="Acme",
        contact_email="a@acme.example",
        headline="Bins",
        body="Fast.",
        link_url="https://acme.example",
        starts_on="2026-01-01",
        ends_on="2026-12-31",
        status=Sponsor.APPROVED,
    )
    sponsor.image = images.clean(picture())
    sponsor.save()
    user = factories.user(active=None)
    html = digest.build_email(user.digest, [factories.permit()], free_plan(), sponsor).alternatives[0][0]
    assert f'src="{sponsor.image_url}"' in html and 'alt="Acme"' in html


def test_bad_upload_is_an_error_on_the_form(client):
    resp = order(client, image=SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg"))
    assert resp.status_code == 200 and not Sponsor.objects.exists()
    assert resp.context["form"].errors["image"]


def test_without_storage_the_upload_field_is_hidden(client, settings):
    settings.SPONSOR_IMAGES_ENABLED = False
    body = client.get(reverse("sponsors:advertise")).content.decode()
    assert 'name="image"' not in body
    settings.SPONSOR_IMAGES_ENABLED = True
    body = client.get(reverse("sponsors:advertise")).content.decode()
    assert 'name="image"' in body and 'enctype="multipart/form-data"' in body


def test_check_bucket_round_trips_a_file(tmp_path, settings):
    from io import StringIO

    from django.core.management import call_command

    settings.STORAGES = {**settings.STORAGES, "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}}
    settings.MEDIA_ROOT = tmp_path
    out = StringIO()
    call_command("check_bucket", stdout=out)
    assert "OK: wrote, read back and deleted" in out.getvalue()
    assert not any(tmp_path.rglob("*.txt"))


def test_railway_bucket_variable_names_are_accepted(monkeypatch):
    import importlib

    import config.settings as s

    for name in ("AWS_STORAGE_BUCKET_NAME", "AWS_S3_ENDPOINT_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BUCKET", "tidy-tin-abc123")
    monkeypatch.setenv("ENDPOINT", "https://t3.storageapi.dev")
    monkeypatch.setenv("REGION", "auto")
    monkeypatch.setenv("ACCESS_KEY_ID", "key")
    monkeypatch.setenv("SECRET_ACCESS_KEY", "secret")
    try:
        reloaded = importlib.reload(s)
        options = reloaded.STORAGES["default"]["OPTIONS"]
        assert reloaded.BUCKET_NAME == "tidy-tin-abc123"
        assert options["endpoint_url"] == "https://t3.storageapi.dev" and options["region_name"] == "auto"
        assert options["access_key"] == "key" and options["secret_key"] == "secret"
    finally:
        for name in ("BUCKET", "ENDPOINT", "REGION", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
            monkeypatch.delenv(name)
        importlib.reload(s)
