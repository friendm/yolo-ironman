import io
import re
from urllib.parse import urlsplit

import pytest
from bio.models import Link, Page
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

User = get_user_model()
BROWSER = {"HTTP_USER_AGENT": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


def make_page(handle="mikeselectric", email="mike@example.com", **fields):
    user = User.objects.create_user(username=email, email=email)
    fields.setdefault("states", "GA")
    return Page.objects.create(owner=user, handle=handle, **fields)


def sign_in_link(body: str) -> str:
    return urlsplit(re.search(r"https?://\S+", body).group(0)).path


@pytest.mark.django_db
def test_signup_creates_page_and_emails_a_one_time_link(client):
    response = client.post("/", {"email": "Mike@Example.com", "handle": "MikesElectric"})
    assert response.status_code == 200
    assert "Check your email" in response.content.decode()
    page = Page.objects.get()
    assert page.handle == "mikeselectric"
    assert page.owner.email == "mike@example.com"
    assert len(mail.outbox) == 1
    path = sign_in_link(mail.outbox[0].body)

    # Opening the link (or an email scanner opening it) doesn't sign in; the button does.
    assert client.get(path).status_code == 200
    assert client.get("/edit").status_code == 302
    assert client.post(path).status_code == 302
    assert client.get("/edit").url == "/setup/area"  # a new page must say which states it covers first

    # The link works once.
    client.logout()
    assert client.post(path).status_code == 400


@pytest.mark.django_db
def test_signup_with_existing_email_sends_a_link_without_a_new_page(client):
    make_page()
    response = client.post("/", {"email": "mike@example.com", "handle": "another-name"})
    assert "Check your email" in response.content.decode()
    assert Page.objects.count() == 1
    assert len(mail.outbox) == 1


@pytest.mark.django_db
@pytest.mark.parametrize("handle", ["ab", "edit", "login", "go", "has space", "-dash", "x" * 31, "tradesbio"])
def test_bad_or_reserved_handles_are_rejected(client, handle):
    response = client.post("/", {"email": "a@example.com", "handle": handle})
    assert response.status_code == 400
    assert not Page.objects.exists()


@pytest.mark.django_db
def test_taken_handle_is_rejected(client):
    make_page()
    response = client.post("/", {"email": "other@example.com", "handle": "mikeselectric"})
    assert response.status_code == 400
    assert "taken" in response.content.decode()


@pytest.mark.django_db
def test_login_reply_is_the_same_for_unknown_emails(client):
    make_page()
    known = client.post("/login", {"email": "mike@example.com"})
    unknown = client.post("/login", {"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 200
    assert "Check your email" in unknown.content.decode()
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_login_links_are_rate_limited(client):
    make_page()
    client.post("/login", {"email": "mike@example.com"})
    client.post("/login", {"email": "mike@example.com"})
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_public_page_shows_details_and_counts_views(client):
    page = make_page(
        name="Mike's Electric", trade="Licensed electrician", service_area="Atlanta", phone="(404) 555-0100"
    )
    Link.objects.create(page=page, label="Google reviews", url="https://g.page/mikes")
    html = client.get("/mikeselectric", **BROWSER).content.decode()
    assert "Mike&#x27;s Electric" in html
    assert 'href="tel:+14045550100"' in html
    assert 'href="sms:+14045550100"' in html
    assert "Google reviews" in html
    assert "https://g.page/mikes" not in html  # links go through /go/ for click counts
    assert "<script" not in html
    page.refresh_from_db()
    assert page.views == 1
    client.get("/mikeselectric", HTTP_USER_AGENT="facebookexternalhit/1.1")
    page.refresh_from_db()
    assert page.views == 1  # link previews don't count


@pytest.mark.django_db
def test_handle_lookup_is_case_insensitive(client):
    make_page()
    response = client.get("/MikesElectric")
    assert response.status_code == 301 and response["Location"] == "/mikeselectric"


@pytest.mark.django_db
def test_hidden_and_disabled_pages_404_for_visitors_but_owner_sees_hidden(client):
    page = make_page(is_live=False)
    assert client.get("/mikeselectric").status_code == 404
    client.force_login(page.owner)
    response = client.get("/mikeselectric")
    assert response.status_code == 200 and "Only you can see this page" in response.content.decode()
    Page.objects.filter(pk=page.pk).update(is_disabled=True)
    assert client.get("/mikeselectric").status_code == 404
    assert client.get("/nobody-here").status_code == 404


@pytest.mark.django_db
def test_go_counts_clicks_and_redirects(client):
    link = Link.objects.create(page=make_page(), label="Site", url="https://example.com/")
    response = client.get(f"/go/{link.pk}", **BROWSER)
    assert response.status_code == 302 and response["Location"] == "https://example.com/"
    link.refresh_from_db()
    assert link.clicks == 1
    Page.objects.update(is_live=False)
    assert client.get(f"/go/{link.pk}").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize(
    "url,ok,stored",
    [
        ("g.page/mikes", True, "https://g.page/mikes"),
        ("http://example.com", True, "http://example.com"),
        ("javascript:alert(1)", False, None),
        ("data:text/html,hi", False, None),
        ("JaVaScRiPt:alert(1)", False, None),
        ("not a url", False, None),
    ],
)
def test_link_urls_must_be_web_addresses(client, url, ok, stored):
    page = make_page()
    client.force_login(page.owner)
    client.post("/edit/links/add", {"link-label": "Thing", "link-url": url})
    links = list(page.links.all())
    assert bool(links) == ok
    if ok:
        assert links[0].url == stored


@pytest.mark.django_db
def test_owner_can_edit_reorder_and_delete_links(client):
    page = make_page()
    client.force_login(page.owner)
    for label in ("One", "Two", "Three"):
        client.post("/edit/links/add", {"link-label": label, "link-url": f"example.com/{label}"})
    three = page.links.get(label="Three")
    client.post(f"/edit/links/{three.pk}/up")
    assert [x.label for x in page.links.all()] == ["One", "Three", "Two"]
    client.post(f"/edit/links/{three.pk}", {"link-label": "3", "link-url": "example.com/3"})
    client.post(f"/edit/links/{page.links.get(label='One').pk}/delete")
    assert [x.label for x in page.links.all()] == ["3", "Two"]


@pytest.mark.django_db
def test_people_cannot_touch_other_peoples_links(client):
    mine = make_page()
    theirs = make_page(handle="someone-else", email="else@example.com")
    link = Link.objects.create(page=theirs, label="Theirs", url="https://example.com")
    client.force_login(mine.owner)
    assert client.post(f"/edit/links/{link.pk}/delete").status_code == 404
    assert client.post(f"/edit/links/{link.pk}", {"link-label": "x", "link-url": "evil.com"}).status_code == 404
    assert Link.objects.filter(pk=link.pk, label="Theirs").exists()


@pytest.mark.django_db
def test_edit_page_saves_details(client):
    page = make_page()
    client.force_login(page.owner)
    data = {
        "page-handle": "mikes-electric", "page-name": "Mike's Electric", "page-trade": "Electrician",
        "page-service_area": "Atlanta", "page-bio": "Panels and EV chargers.", "page-phone": "404-555-0100",
        "page-show_text": "on", "page-email": "", "page-license": "EN123", "page-theme": "navy", "page-is_live": "on",
        "page-states": ["GA", "SC"],
    }  # fmt: skip
    response = client.post("/edit", data)
    assert response.status_code == 302
    page.refresh_from_db()
    assert (page.handle, page.theme, page.license) == ("mikes-electric", "navy", "EN123")
    assert client.post("/edit", {**data, "page-phone": "555"}).status_code == 400


@pytest.mark.django_db
def test_vcard_and_qr_codes(client):
    make_page(name="Mike's Electric", phone="404-555-0100", email="hi@mikes.com")
    card = client.get("/mikeselectric/contact.vcf")
    body = card.content.decode()
    assert card["Content-Type"].startswith("text/vcard")
    assert "FN:Mike's Electric" in body and "TEL;TYPE=WORK,VOICE:+14045550100" in body
    svg = client.get("/mikeselectric/qr.svg")
    assert svg["Content-Type"] == "image/svg+xml" and b"<svg" in svg.content
    png = client.get("/mikeselectric/qr.png?download=1")
    assert png.content[:4] == b"\x89PNG" and "attachment" in png["Content-Disposition"]


@pytest.mark.django_db
def test_delete_account_needs_delete_typed(client):
    page = make_page()
    client.force_login(page.owner)
    for attempt in ("wrong", "mikeselectric", "delete"):
        response = client.post("/edit/delete-account", {"confirm": attempt})
        assert response.status_code == 400 and "Type DELETE in capital letters" in response.content.decode()
    assert Page.objects.exists()
    client.post("/edit/delete-account", {"confirm": "DELETE"})
    assert not Page.objects.exists() and not User.objects.exists()


@pytest.mark.django_db
def test_security_headers_and_health(client):
    response = client.get("/")
    assert "script-src 'self'" in response["Content-Security-Policy"]
    assert response["X-Frame-Options"] == "DENY"
    assert client.get("/healthz").content == b"ok"
    assert b"Disallow: /go/" in client.get("/robots.txt").content


@pytest.mark.django_db
@override_settings(ADMIN_URL="secret-admin")
def test_admin_path_is_reserved(client):
    response = client.post("/", {"email": "a@example.com", "handle": "secret-admin"})
    assert response.status_code == 400


def test_edit_requires_sign_in(client):
    response = client.get(reverse("bio:edit"))
    assert response.status_code == 302 and "/login" in response["Location"]


@pytest.mark.django_db
def test_a_failed_sign_in_email_is_logged_not_shown(client, caplog, monkeypatch):
    """The email goes out after the response, so a failure is logged and the visitor still sees the next step."""
    import bio.views

    def broken(*args, **kwargs):
        raise ConnectionError("email service down")

    monkeypatch.setattr(bio.views.EmailMultiAlternatives, "send", broken)
    response = client.post("/", {"email": "down@example.com", "handle": "down-roofing"})
    assert response.status_code == 200
    assert "sign-in email failed" in caplog.text
    assert mail.outbox == []


def test_background_jobs_run_in_a_thread_after_the_commit(settings, transactional_db):
    import threading

    from tb.background import run_in_background

    settings.BACKGROUND_TASKS = True
    done = threading.Event()
    where = []

    def job():
        where.append(threading.current_thread() is not threading.main_thread())
        done.set()

    run_in_background(job, label="job")
    assert done.wait(5) and where == [True]


# Guided setup


@pytest.mark.django_db
def test_signing_in_to_a_new_page_starts_the_guided_setup(client):
    client.post("/", {"email": "new@example.com", "handle": "newroofing"})
    response = client.post(sign_in_link(mail.outbox[0].body))
    assert response.url == "/setup"
    assert client.get("/setup").url == "/setup/business"
    page = client.get("/setup/business").content.decode()
    assert "Step 1 of 9" in page and "Why this matters" in page


@pytest.mark.django_db
def test_each_setup_step_saves_its_fields_and_moves_on(client):
    page = make_page()
    client.force_login(page.owner)
    response = client.post("/setup/business", {"page-name": "Mike's Electric", "page-trade": "Licensed electrician"})
    assert response.url == "/setup/area"
    response = client.post("/setup/phone", {"page-phone": "404 555 0100"})
    assert response.url == "/setup/email"
    page.refresh_from_db()
    assert (page.name, page.trade, page.phone, page.show_text) == (
        "Mike's Electric",
        "Licensed electrician",
        "404 555 0100",
        False,
    )
    # Only the step's own fields change: the handle and theme are untouched.
    assert page.handle == "mikeselectric" and page.theme == "slate"


@pytest.mark.django_db
def test_setup_steps_validate_and_can_be_skipped(client):
    page = make_page()
    client.force_login(page.owner)
    response = client.post("/setup/phone", {"page-phone": "12"})
    assert response.status_code == 400 and "full phone number" in response.content.decode()
    assert client.post("/setup/phone", {"page-phone": "12", "skip": "1"}).url == "/setup/email"
    page.refresh_from_db()
    assert page.phone == ""


@pytest.mark.django_db
def test_setup_resumes_at_the_first_unfilled_step(client):
    page = make_page(name="Mike's Electric", trade="Electrician", service_area="Atlanta")
    client.force_login(page.owner)
    assert client.get("/setup").url == "/setup/phone"
    assert "Continue setup" in client.get("/edit").content.decode()


@pytest.mark.django_db
def test_links_added_during_setup_return_to_the_setup(client):
    page = make_page()
    client.force_login(page.owner)
    assert "Google reviews" in client.get("/setup/links").content.decode()  # an idea to start from
    response = client.post(
        "/edit/links/add", {"link-label": "Google reviews", "link-url": "g.page/r/abc/review", "return_to": "setup"}
    )
    assert response.url == "/setup/links#add"
    assert page.links.get().url == "https://g.page/r/abc/review"


@pytest.mark.django_db
def test_theme_step_and_finish(client):
    page = make_page()
    client.force_login(page.owner)
    assert client.post("/setup/look", {"page-theme": "navy"}).url == "/setup/share"
    assert "Download PNG" in client.get("/setup/share").content.decode()
    assert client.post("/setup/share").url == "/edit"
    page.refresh_from_db()
    assert page.theme == "navy" and page.setup_done
    assert "Continue setup" not in client.get("/edit").content.decode()


@pytest.mark.django_db
def test_setup_needs_sign_in_and_a_real_step(client):
    assert client.get("/setup/business").status_code == 302
    page = make_page()
    client.force_login(page.owner)
    assert client.get("/setup/nope").status_code == 404


@pytest.mark.django_db
def test_setup_is_a_reserved_page_name(client):
    response = client.post("/", {"email": "x@example.com", "handle": "setup"})
    assert "reserved" in response.content.decode()


# Google Analytics


@pytest.mark.django_db
def test_google_analytics_on_tradesbio_pages_but_not_public_pages(client, settings):
    settings.GOOGLE_ANALYTICS_ID = "G-TBTEST123"
    home = client.get("/").content.decode()
    assert 'data-ga-id="G-TBTEST123"' in home and "ga.js" in home
    assert "Google Analytics" in client.get("/about").content.decode()
    make_page()
    public = client.get("/mikeselectric", **BROWSER).content.decode()
    assert "ga.js" not in public and "G-TBTEST123" not in public


@pytest.mark.django_db
def test_google_analytics_off_without_an_id_or_with_global_privacy_control(client, settings):
    settings.GOOGLE_ANALYTICS_ID = ""
    assert "ga.js" not in client.get("/").content.decode()
    settings.GOOGLE_ANALYTICS_ID = "G-TBTEST123"
    assert "ga.js" not in client.get("/", HTTP_SEC_GPC="1").content.decode()


@pytest.mark.django_db
def test_tag_manager_on_tradesbio_pages_but_not_public_pages_or_with_global_privacy_control(client):
    response = client.get("/")
    assert "gtm.js" in response.content.decode()
    assert "script-src 'self' https://www.googletagmanager.com" in response["Content-Security-Policy"]
    assert "Google Tag Manager" in client.get("/about").content.decode()
    assert "gtm.js" not in client.get("/", HTTP_SEC_GPC="1").content.decode()
    make_page()
    assert "gtm.js" not in client.get("/mikeselectric", **BROWSER).content.decode()


# License photos


def _photo(name="license.jpg", size=(800, 500), fmt="JPEG", exif=True):
    import io

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    img = Image.new("RGB", size, (200, 180, 40))
    out = io.BytesIO()
    if exif:
        data = Image.Exif()
        data[0x010F] = "PhoneMaker"  # camera make, as a stand-in for EXIF/GPS data that must be dropped
        img.save(out, fmt, exif=data)
    else:
        img.save(out, fmt)
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


def _edit_data(page, **extra):
    data = {f"page-{k}": v for k, v in {
        "handle": page.handle, "name": page.name, "trade": "", "service_area": "", "bio": "", "phone": "",
        "email": "", "license": "EN-123", "theme": page.theme, "is_live": "on", "states": "GA",
    }.items()}  # fmt: skip
    data.update(extra)
    return data


@pytest.mark.django_db
def test_license_photo_upload_is_cleaned_and_shown_on_the_page(client):
    from PIL import Image

    page = make_page()
    client.force_login(page.owner)
    response = client.post("/edit", _edit_data(page, **{"page-license_photo": _photo()}))
    assert response.status_code == 302
    page.refresh_from_db()
    assert page.license_photo and page.license_photo.name.endswith(".jpg")
    with page.license_photo.open("rb") as f:
        assert not Image.open(f).getexif()  # camera data stripped

    public = client.get("/mikeselectric", **BROWSER).content.decode()
    assert "View license" in public and page.license_photo_url in public
    client.logout()
    photo = client.get(page.license_photo_url)
    assert photo.status_code == 200 and photo["Content-Type"] == "image/jpeg"
    assert client.get("/mikeselectric/license/someone-else.jpg").status_code == 404


@pytest.mark.django_db
def test_license_photo_rejects_files_that_are_not_images(client):
    from django.core.files.uploadedfile import SimpleUploadedFile

    page = make_page()
    client.force_login(page.owner)
    fake = SimpleUploadedFile("license.jpg", b"<script>alert(1)</script>", content_type="image/jpeg")
    response = client.post("/edit", _edit_data(page, **{"page-license_photo": fake}))
    assert response.status_code == 400
    page.refresh_from_db()
    assert not page.license_photo


@pytest.mark.django_db
def test_replacing_or_removing_the_license_photo_deletes_the_old_file(client):
    from django.core.files.storage import default_storage

    page = make_page()
    client.force_login(page.owner)
    client.post("/edit", _edit_data(page, **{"page-license_photo": _photo()}))
    page.refresh_from_db()
    first = page.license_photo.name
    client.post("/edit", _edit_data(page, **{"page-license_photo": _photo(exif=False)}))
    page.refresh_from_db()
    assert page.license_photo.name != first and not default_storage.exists(first)
    # Saving other fields keeps the photo.
    client.post("/edit", _edit_data(page, **{"page-name": "Mike's"}))
    page.refresh_from_db()
    second = page.license_photo.name
    assert second
    client.post("/edit", _edit_data(page, **{"page-remove_license_photo": "on"}))
    page.refresh_from_db()
    assert not page.license_photo and not default_storage.exists(second)


@pytest.mark.django_db
def test_license_photo_of_a_hidden_page_is_only_for_its_owner(client):
    page = make_page()
    client.force_login(page.owner)
    client.post("/edit", _edit_data(page, **{"page-license_photo": _photo(), "page-is_live": ""}))
    page.refresh_from_db()
    assert not page.is_live
    assert client.get(page.license_photo_url).status_code == 200
    client.logout()
    assert client.get(page.license_photo_url).status_code == 404


@pytest.mark.django_db
def test_no_photo_upload_without_storage(client, settings):
    settings.LICENSE_PHOTOS_ENABLED = False
    page = make_page()
    client.force_login(page.owner)
    assert 'type="file"' not in client.get("/edit").content.decode()


@pytest.mark.django_db
def test_setup_license_step_takes_a_photo_and_other_steps_do_not_show_it(client):
    page = make_page()
    client.force_login(page.owner)
    assert 'type="file"' in client.get("/setup/license").content.decode()
    assert 'type="file"' not in client.get("/setup/business").content.decode()
    response = client.post("/setup/license", {"page-license": "EN-1", "page-license_photo": _photo()})
    assert response.url == "/setup/about"
    page.refresh_from_db()
    assert page.license == "EN-1" and page.license_photo
    # A later step keeps the photo.
    client.post("/setup/about", {"page-bio": "Licensed and insured."})
    page.refresh_from_db()
    assert page.license_photo and page.bio == "Licensed and insured."


@pytest.mark.django_db
def test_send_another_resends_the_link(client):
    response = client.post("/", {"email": "again@example.com", "handle": "again-plumbing"})
    html = response.content.decode()
    assert 'name="email" value="again@example.com"' in html and "Send another link" in html
    cache.clear()  # a minute later
    client.post(reverse("bio:login"), {"email": "again@example.com"})
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_too_soon_says_so_the_same_way_for_unknown_emails(client):
    client.post("/", {"email": "soon@example.com", "handle": "soon-roofing"})
    known = client.post(reverse("bio:login"), {"email": "soon@example.com"}).content.decode()
    client.post(reverse("bio:login"), {"email": "nobody@example.com"})
    unknown = client.post(reverse("bio:login"), {"email": "nobody@example.com"}).content.decode()
    assert "less than a minute ago" in known

    def same(html, email):
        return re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", html.replace(email, "X"))

    assert same(known, "soon@example.com") == same(unknown, "nobody@example.com")
    assert len(mail.outbox) == 1


@pytest.mark.django_db
@override_settings(ALLOWED_HOSTS=["tradesbio.up.railway.app"])
def test_sign_in_link_uses_the_address_the_visitor_is_on(client):
    client.post("/", {"email": "host@example.com", "handle": "host-hvac"}, HTTP_HOST="tradesbio.up.railway.app")
    message = mail.outbox[0]
    assert "http://tradesbio.up.railway.app/login/" in message.body
    html = message.alternatives[0][0]
    assert "Sign in to" in html and "http://tradesbio.up.railway.app/login/" in html


@pytest.mark.django_db
@override_settings(DEBUG=False, EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
def test_missing_email_key_is_logged(client, caplog):
    client.post("/", {"email": "nokey@example.com", "handle": "nokey-tile"})
    assert "RESEND_API_KEY" in caplog.text


@override_settings(DEFAULT_FROM_EMAIL="TradesBio <hello@mail.tradesbio.com>")
def test_send_test_email_command():
    out = io.StringIO()
    call_command("send_test_email", "me@example.com", stdout=out)
    assert "Sent to me@example.com" in out.getvalue()
    assert mail.outbox[0].to == ["me@example.com"]


@pytest.mark.django_db
@pytest.mark.parametrize("where, back", [({}, "/edit"), ({"return_to": "setup"}, "/setup/links")])
def test_a_link_missing_its_address_says_which_box_and_keeps_the_name(client, where, back):
    page = make_page()
    client.force_login(page.owner)
    response = client.post("/edit/links/add", {"link-label": "Google reviews", "link-url": "", **where})
    assert response.url.startswith(back)
    html = client.get(response.url).content.decode()
    assert "Paste or type the web address this link should open." in html
    assert 'value="Google reviews"' in html
    assert not page.links.exists()
    # Shown once: a reload gives a clean form again.
    assert "Paste or type the web address" not in client.get(response.url).content.decode()


def _logo(size=300, transparent=True):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGBA" if transparent else "RGB", (size, size), (249, 115, 22, 255)).save(out, "PNG")
    return SimpleUploadedFile("logo.png", out.getvalue(), content_type="image/png")


@pytest.mark.django_db
def test_logo_replaces_the_initials_and_goes_in_the_contact_card(client):
    page = make_page(name="Mike's Electric")
    client.force_login(page.owner)
    assert ">ME<" in client.get("/mikeselectric", **BROWSER).content.decode()
    response = client.post("/edit", _edit_data(page, **{"page-logo": _logo()}))
    assert response.status_code == 302
    page.refresh_from_db()
    assert page.logo.name.startswith("logos/") and page.logo.name.endswith(".png")  # see-through stays PNG
    public = client.get("/mikeselectric", **BROWSER).content.decode()
    assert page.logo_url in public and ">ME<" not in public and "has-logo" in public
    client.logout()
    image = client.get(page.logo_url)
    assert image.status_code == 200 and image["Content-Type"] == "image/png"
    assert image["Content-Security-Policy"] == "default-src 'none'; sandbox"
    card = client.get(reverse("bio:vcard", args=["mikeselectric"])).content.decode()
    assert "PHOTO;ENCODING=b;TYPE=PNG:" in card
    assert all(len(line) <= 75 for line in card.split("\r\n"))


@pytest.mark.django_db
def test_logo_can_be_removed_and_keeps_the_license_photo(client):
    from django.core.files.storage import default_storage

    page = make_page()
    client.force_login(page.owner)
    client.post("/edit", _edit_data(page, **{"page-logo": _logo(), "page-license_photo": _photo()}))
    page.refresh_from_db()
    logo, license_photo = page.logo.name, page.license_photo.name
    assert logo and license_photo
    client.post("/edit", _edit_data(page, **{"page-remove_logo": "on"}))
    page.refresh_from_db()
    assert not page.logo and not default_storage.exists(logo)
    assert page.license_photo.name == license_photo and default_storage.exists(license_photo)


@pytest.mark.django_db
def test_logo_must_be_a_real_image_of_a_usable_size(client):
    page = make_page()
    client.force_login(page.owner)
    response = client.post("/edit", _edit_data(page, **{"page-logo": _logo(size=40)}))
    assert response.status_code == 400 and "at least 100 pixels" in response.content.decode()
    page.refresh_from_db()
    assert not page.logo


@pytest.mark.django_db
def test_setup_look_step_takes_a_logo(client):
    page = make_page()
    client.force_login(page.owner)
    html = client.get("/setup/look").content.decode()
    assert 'name="page-logo"' in html and "replaces the initials" in html
    response = client.post("/setup/look", {"page-theme": "slate", "page-logo": _logo(transparent=False)})
    assert response.status_code == 302
    page.refresh_from_db()
    assert page.logo.name.endswith(".jpg") and page.theme == "slate"
    assert page.logo_url in client.get("/setup/share").content.decode()  # the preview shows it


@pytest.mark.django_db
def test_deleting_the_account_deletes_the_logo(client):
    from django.core.files.storage import default_storage

    page = make_page()
    client.force_login(page.owner)
    client.post("/edit", _edit_data(page, **{"page-logo": _logo()}))
    page.refresh_from_db()
    name = page.logo.name
    client.post("/edit/delete-account", {"confirm": "DELETE"})
    assert not default_storage.exists(name)


@pytest.mark.django_db
def test_insurance_shows_on_the_page_and_in_the_contact_card(client):
    page = make_page()
    client.force_login(page.owner)
    response = client.post("/edit", _edit_data(page, **{"page-insurance": "General liability $2M, workers' comp"}))
    assert response.status_code == 302
    public = client.get("/mikeselectric", **BROWSER).content.decode()
    assert "Insured · General liability $2M, workers&#x27; comp" in public
    card = client.get(reverse("bio:vcard", args=["mikeselectric"])).content.decode()
    assert "Insured: General liability $2M" in card


@pytest.mark.django_db
def test_setup_license_step_asks_for_insurance(client):
    page = make_page()
    client.force_login(page.owner)
    html = client.get("/setup/license").content.decode()
    assert "License and insurance" in html and 'name="page-insurance"' in html and "workers&#x27; comp" in html
    response = client.post("/setup/license", {"page-insurance": "Insured with State Farm"})
    assert response.url == "/setup/about"
    page.refresh_from_db()
    assert page.insurance == "Insured with State Farm"
    # Insurance alone counts the step as done (some trades need no license).
    assert "Insured · Insured with State Farm" in client.get("/setup/about").content.decode()


@pytest.mark.django_db
def test_public_page_shows_its_qr_code_and_share_buttons(client):
    make_page(name="Mike's Electric")
    html = client.get("/mikeselectric", **BROWSER).content.decode()
    qr = reverse("bio:qr", args=["mikeselectric", "svg"])
    assert f'src="{qr}"' in html and "Scan with a phone camera" in html
    assert 'href="sms:?&amp;body=Mike%27s%20Electric%3A%20https%3A//tradesbio.com/mikeselectric"' in html
    assert 'href="mailto:?subject=Mike%27s%20Electric&amp;body=' in html
    assert reverse("bio:qr", args=["mikeselectric", "png"]) + "?download=1" in html
    assert "<script" not in html  # public pages stay script-free
    image = client.get(qr)
    assert image.status_code == 200 and image["Content-Type"] == "image/svg+xml"


@pytest.mark.django_db
def test_terms_page_and_footer(client, settings):
    settings.LEGAL_NAME = "Acme Pages LLC"
    settings.LEGAL_STATE = "Florida"
    settings.CONTACT_EMAIL = "help@example.com"
    page = client.get(reverse("bio:terms")).content.decode()
    assert "Terms of service" in page
    assert "Acme Pages LLC" in page
    assert "laws of the State of Florida" in page
    assert "help@example.com" in page
    assert "doesn&#x27;t verify licenses" in page or "doesn't verify licenses" in page
    home = client.get("/").content.decode()
    assert reverse("bio:terms") in home
    assert "By claiming a page you agree" in home


@pytest.mark.django_db
def test_terms_without_state_has_no_governing_law(client, settings):
    settings.LEGAL_STATE = ""
    assert "Governing law" not in client.get(reverse("bio:terms")).content.decode()


@pytest.mark.django_db
def test_privacy_section_and_redirect(client):
    page = client.get(reverse("bio:about")).content.decode()
    assert 'id="privacy"' in page and "under 13" in page
    response = client.get("/privacy")
    assert response.status_code == 301 and response["Location"].endswith("/about#privacy")


@pytest.mark.django_db
def test_public_page_disclaimer_and_report_link(client, settings):
    settings.CONTACT_EMAIL = "help@example.com"
    make_page(license="EC123", is_live=True, setup_done=True)
    html = client.get("/mikeselectric", **BROWSER).content.decode()
    assert "check licenses, insurance or reviews" in html
    assert "mailto:help@example.com?subject=Report" in html
    assert "<script" not in html
    settings.CONTACT_EMAIL = ""
    assert "Report this page" not in client.get("/mikeselectric", **BROWSER).content.decode()


@pytest.mark.django_db
def test_setup_requires_states_and_has_no_skip(client):
    page = make_page(states="")
    client.force_login(page.owner)
    html = client.get("/setup/area").content.decode()
    assert 'name="page-states"' in html and 'value="GA"' in html
    assert 'name="skip"' not in html
    # Skipping or saving without a state doesn't move on.
    assert client.post("/setup/area", {"skip": "1"}).status_code == 400
    response = client.post("/setup/area", {"page-service_area": "Atlanta"})
    assert response.status_code == 400
    assert "Pick at least one state you work in." in response.content.decode()
    # Later steps, the editor and finishing all send you back until a state is picked.
    for path in ("/setup/phone", "/setup/share", "/edit"):
        assert client.get(path).url == "/setup/area", path
    assert client.post("/setup/share").url == "/setup/area"
    page.refresh_from_db()
    assert not page.setup_done
    # Earlier steps stay open.
    assert client.get("/setup/business").status_code == 200

    response = client.post("/setup/area", {"page-states": ["SC", "GA", "XX"][:2], "page-service_area": "Atlanta"})
    assert response.url == "/setup/phone"
    page.refresh_from_db()
    assert page.states == "GA,SC"  # stored in list order
    assert client.get("/edit").status_code == 200


@pytest.mark.django_db
def test_unknown_state_is_refused(client):
    page = make_page()
    client.force_login(page.owner)
    assert client.post("/setup/area", {"page-states": ["ZZ"]}).status_code == 400


@pytest.mark.django_db
def test_editor_requires_a_state(client):
    page = make_page()
    client.force_login(page.owner)
    response = client.post("/edit", _edit_data(page, **{"page-states": []}))
    assert response.status_code == 400
    assert "Pick at least one state you work in." in response.content.decode()
    html = client.get("/edit").content.decode()
    assert re.search(r'value="GA"[^>]*checked', html)


@pytest.mark.django_db
def test_states_show_on_the_page_and_in_the_contact_card(client):
    make_page(states="GA,SC", service_area="Atlanta")
    html = client.get("/mikeselectric", **BROWSER).content.decode()
    assert "Serving Georgia and South Carolina" in html
    card = client.get("/mikeselectric/contact.vcf").content.decode()
    assert "Works in Georgia and South Carolina" in card


def test_describe_states():
    from bio import states

    assert states.describe(["GA"]) == "Georgia"
    assert states.describe(["GA", "SC", "NC"]) == "Georgia, South Carolina and North Carolina"
    assert states.describe(["GA", "SC", "NC", "TN"]) == "GA, SC, NC and TN"
    assert states.join(["sc", "GA", "GA", "nope"]) == "GA,SC"


@pytest.mark.django_db
def test_new_pulls_is_offered_after_setup(client, settings):
    settings.NEWPULLS_URL = "https://newpulls.com"
    page = make_page()
    client.force_login(page.owner)
    html = client.get("/setup/share").content.decode()
    assert "Get leads today" in html
    assert "https://newpulls.com/free/?utm_source=tradesbio&amp;utm_medium=referral&amp;utm_campaign=setup" in html
    assert "Get leads today" not in client.get("/setup/business").content.decode()
    assert "Get leads today" not in client.get("/edit").content.decode()  # not until setup is done
    client.post("/setup/share")
    assert "utm_campaign=editor" in client.get("/edit").content.decode()
    settings.NEWPULLS_URL = ""
    assert "Get leads today" not in client.get("/edit").content.decode()


@pytest.mark.django_db
def test_domain_card_hidden_until_an_affiliate_link_is_set(client, settings):
    settings.DOMAIN_AFFILIATE_URL = ""
    page = make_page(setup_done=True)
    client.force_login(page.owner)
    assert "Want your own web address?" not in client.get("/edit").content.decode()
    assert "affiliate" not in client.get("/terms").content.decode()

    settings.DOMAIN_AFFILIATE_URL = "https://www.anrdoezrs.net/click-123-456"
    html = client.get("/edit").content.decode()
    assert "Want your own web address?" in html
    assert 'href="https://www.anrdoezrs.net/click-123-456" target="_blank" rel="sponsored noopener"' in html
    assert "may earn a fee" in html
    assert page.public_url in html
    assert "affiliate links" in client.get("/terms").content.decode()

    Page.objects.update(setup_done=False)
    assert "Want your own web address?" not in client.get("/edit").content.decode()
