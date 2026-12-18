from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from digests import digest
from digests.models import DigestPreference
from records.models import Permit

from . import factories

pytestmark = pytest.mark.django_db
ET = ZoneInfo("America/New_York")


def backdate(pref, when):
    DigestPreference.objects.filter(pk=pref.pk).update(created_at=when)
    pref.refresh_from_db()


def test_permits_for_filters_by_area_keyword_window_and_age():
    u = factories.user(jurisdictions=["City of Atlanta"], keywords="restaurant, tenant")
    pref = u.digest
    backdate(pref, timezone.now() - timedelta(days=1))
    factories.permit("A1", description="Restaurant remodel")
    factories.permit("A2", record_type="Tenant Finish")
    factories.permit("A3", description="Deck repair")  # no keyword
    factories.permit("G1", jurisdiction="Gwinnett County (unincorporated)", description="restaurant")  # other area
    factories.permit("OLD", description="restaurant", opened_date=date.today() - timedelta(days=200))  # backfill
    early = factories.permit("SEEN", description="restaurant")
    Permit.objects.filter(pk=early.pk).update(first_seen_at=timezone.now() - timedelta(days=3))  # before window
    assert sorted(p.record_id for p in digest.permits_for(pref, timezone.now())) == ["A1", "A2"]


def test_permits_for_leaves_out_non_permit_records_and_drafts(settings):
    pref = factories.user().digest
    backdate(pref, timezone.now() - timedelta(days=1))
    factories.permit("BB-1", record_type="Commercial Alteration")
    factories.permit("26TMP-000001", record_type="Commercial Alteration")
    factories.permit("26CAP-1", record_type="Business Licenses")
    factories.permit("26CAP-2", record_type="Arborist Dead Dying Hazardous Tree")
    factories.permit("26CAP-3", record_type="Building Complaint")
    assert [p.record_id for p in digest.permits_for(pref, timezone.now())] == ["BB-1"]
    settings.DIGEST_INCLUDE_TEMPORARY = True
    settings.DIGEST_EXCLUDE_TYPE_WORDS = []
    assert len(digest.permits_for(pref, timezone.now())) == 5


def test_send_due_emails_only_paying_enabled_subscribers(mailoutbox):
    paying = factories.user("pay@example.com", active=True)
    factories.user("lapsed@example.com", active=False)
    factories.user("nosub@example.com", active=None)
    factories.user("off@example.com", active=True, is_enabled=False)
    for pref in DigestPreference.objects.all():
        backdate(pref, timezone.now() - timedelta(days=1))
    factories.permit("BB-1", address="100 Example St NE")

    stats = digest.send_due()
    assert stats["sent"] == 1
    assert [m.to for m in mailoutbox] == [["pay@example.com"]]
    msg = mailoutbox[0]
    assert "BB-1" in msg.body and "100 Example St NE" in msg.body
    assert msg.subject.startswith("1 new permit ")
    assert msg.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert "BB-1" in msg.alternatives[0][0]
    paying.digest.refresh_from_db()
    assert paying.digest.last_sent_at is not None

    # Run again right away: not due, nothing sent.
    assert digest.send_due()["not_due"] == 1 and len(mailoutbox) == 1


def test_nothing_new_sends_nothing_and_keeps_the_window_open(mailoutbox):
    u = factories.user()
    backdate(u.digest, timezone.now() - timedelta(days=1))
    assert digest.send_due()["empty"] == 1 and not mailoutbox
    u.digest.refresh_from_db()
    assert u.digest.last_sent_at is None


def test_weekly_digest_waits_for_monday():
    pref = factories.user(frequency="weekly").digest
    monday = datetime(2026, 11, 30, 7, 0, tzinfo=ET)
    pref.last_sent_at = monday - timedelta(days=7)
    assert pref.is_due(monday)
    assert not pref.is_due(monday + timedelta(days=1))
    pref.last_sent_at = monday - timedelta(days=2)
    assert not pref.is_due(monday)
    # A new subscriber (nothing sent yet) also waits for Monday: the welcome email covers the days until then.
    pref.last_sent_at = None
    assert not pref.is_due(monday + timedelta(days=2)) and pref.is_due(monday)


def test_a_new_free_subscriber_gets_the_welcome_now_then_the_digest_on_monday(client, mailoutbox):
    """Signs up on a Wednesday: welcome email at once, nothing Thursday, the weekly digest on Monday, then
    nothing until the Monday after."""
    from records.models import Permit

    from .test_free_plan import confirm_link, signup

    welcome = factories.permit("WELCOME-1", jurisdiction="City of Atlanta, GA", record_type="Residential New")
    Permit.objects.filter(pk=welcome.pk).update(first_seen_at=timezone.now() - timedelta(days=2))
    signup(client)
    link = confirm_link(mailoutbox[0])
    client.get(link[link.index("/free/") :])
    assert mailoutbox[-1].subject.startswith("Welcome:") and "WELCOME-1" in mailoutbox[-1].body
    sent = len(mailoutbox)
    # Replay the following days, as if they had signed up on a Wednesday.
    wednesday = datetime(2026, 12, 2, 10, 0, tzinfo=ET)
    DigestPreference.objects.update(created_at=wednesday)

    def new_permit(record_id, when):
        q = factories.permit(record_id, jurisdiction="City of Atlanta, GA", record_type="Residential New")
        Permit.objects.filter(pk=q.pk).update(first_seen_at=when)

    thursday, monday = wednesday + timedelta(days=1), datetime(2026, 12, 7, 6, 0, tzinfo=ET)
    new_permit("THU-1", thursday - timedelta(hours=2))
    assert digest.send_due(now=thursday)["sent"] == 0 and len(mailoutbox) == sent  # no digest the next morning
    assert digest.send_due(now=monday)["sent"] == 1
    assert "THU-1" in mailoutbox[-1].body and not mailoutbox[-1].subject.startswith("Welcome")
    new_permit("TUE-1", monday + timedelta(days=1))
    assert digest.send_due(now=monday + timedelta(days=2))["sent"] == 0
    assert digest.send_due(now=monday + timedelta(days=7))["sent"] == 1 and "TUE-1" in mailoutbox[-1].body


def test_daily_digest_tolerates_an_early_run():
    pref = factories.user().digest
    now = timezone.now()
    pref.last_sent_at = now - timedelta(hours=21)
    assert pref.is_due(now)
    pref.last_sent_at = now - timedelta(hours=2)
    assert not pref.is_due(now)


def test_unsubscribe_get_asks_and_post_turns_off(client):
    pref = factories.user().digest
    url = reverse("digests:unsubscribe", args=[digest.unsubscribe_token(pref)])
    assert client.get(url).status_code == 200
    pref.refresh_from_db()
    assert pref.is_enabled
    resp = client.post(url)  # no CSRF token, as an RFC 8058 one-click POST would send
    assert resp.status_code == 200
    pref.refresh_from_db()
    assert not pref.is_enabled


def test_unsubscribe_rejects_tampered_token(client):
    pref = factories.user().digest
    token = digest.unsubscribe_token(pref)
    assert client.post(reverse("digests:unsubscribe", args=[token + "x"])).status_code == 400


def test_preferences_form_saves_own_settings(client):
    u = factories.user()
    other = factories.user("other@example.com")
    client.force_login(u)
    resp = client.post(
        reverse("digests:preferences"),
        {"is_enabled": "on", "frequency": "weekly", "jurisdictions": ["City of Atlanta, GA"], "keywords": "retail"},
    )
    assert resp.status_code == 302
    u.digest.refresh_from_db()
    other.digest.refresh_from_db()
    assert (u.digest.frequency, u.digest.jurisdictions, u.digest.keywords) == (
        "weekly",
        ["City of Atlanta, GA"],
        "retail",
    )
    assert other.digest.frequency == "daily"


def test_send_digests_command(mailoutbox):
    u = factories.user()
    backdate(u.digest, timezone.now() - timedelta(days=1))
    factories.permit()
    call_command("send_digests", "--dry-run")
    assert not mailoutbox
    call_command("send_digests")
    assert len(mailoutbox) == 1


def test_issue_date_counts_as_recent_when_opened_long_ago():
    pref = factories.user().digest
    backdate(pref, timezone.now() - timedelta(days=1))
    long_ago = date.today() - timedelta(days=200)
    factories.permit("ISSUED-NOW", opened_date=long_ago, status_date=date.today(), status="ISSUED")
    factories.permit("ONLY-ISSUE", opened_date=None, status_date=date.today())
    factories.permit("STALE", opened_date=long_ago, status_date=long_ago)
    assert sorted(p.record_id for p in digest.permits_for(pref, timezone.now())) == ["ISSUED-NOW", "ONLY-ISSUE"]


def test_no_areas_chosen_means_no_digest(mailoutbox):
    u = factories.user(jurisdictions=[])
    backdate(u.digest, timezone.now() - timedelta(days=1))
    factories.permit()
    assert list(digest.permits_for(u.digest, timezone.now())) == []
    assert digest.send_due()["empty"] == 1 and not mailoutbox


def test_area_choices_are_grouped_by_state():
    from digests.models import jurisdiction_choices

    factories.permit(jurisdiction="Howard County, MD")  # regional sources add areas from the data
    groups = dict(jurisdiction_choices())
    assert ("City of Atlanta, GA", "City of Atlanta") in groups["Georgia"]
    assert ("New York City, NY", "New York City") in groups["New York"]
    assert ("Howard County, MD", "Howard County") in groups["Maryland"]
    assert ("District of Columbia, DC", "District of Columbia") in groups["District of Columbia"]


def test_preferences_require_an_area(client):
    client.force_login(factories.user())
    resp = client.post(reverse("digests:preferences"), {"is_enabled": "on", "frequency": "daily", "keywords": ""})
    assert resp.status_code == 200 and "Pick at least one area." in resp.content.decode()


def test_digest_shows_the_contractor_and_matches_keywords_on_it(mailoutbox):
    from records.models import Contractor

    u = factories.user("pay@example.com", active=True, keywords="winkley")
    backdate(u.digest, timezone.now() - timedelta(days=1))
    acme = Contractor.objects.create(
        state="GA",
        match_key="WINKLEY CONSTRUCTION",
        name="Winkley Construction Inc",
        phone="(770) 252-9056",
        license_number="GEN CONT RLCO001267",
    )
    p = factories.permit("BB-7", record_type="Commercial Alteration")
    Permit.objects.filter(pk=p.pk).update(contractor=acme)
    factories.permit("BB-8", record_type="Commercial Alteration")  # no keyword match
    assert digest.send_due()["sent"] == 1
    msg = mailoutbox[0]
    assert "BB-7" in msg.body and "BB-8" not in msg.body
    assert "Contractor: Winkley Construction Inc · (770) 252-9056 · GEN CONT RLCO001267" in msg.body
    assert 'href="tel:(770) 252-9056"' in msg.alternatives[0][0]


def test_targets_pick_the_leads_and_label_them(mailoutbox):
    u = factories.user("pay@example.com", active=True, targets=["new_homes", "demolition"])
    backdate(u.digest, timezone.now() - timedelta(days=1))
    factories.permit("NEW-1", record_type="Single Family - Detatched", description="Complete Building")
    factories.permit("DEMO-1", record_type="Residential Demolition", description="Demolish house")
    factories.permit("TI-1", record_type="Commercial Alteration", description="Office interior finish")
    factories.permit("HVAC-1", record_type="Residential - HVAC", description="Replace furnace")
    picked = digest.permits_for(u.digest, timezone.now())
    assert sorted(p.record_id for p in picked) == ["DEMO-1", "NEW-1"]
    labels = {p.record_id: p.target_labels for p in picked}
    assert labels == {"NEW-1": ["New homes"], "DEMO-1": ["Demolition and redevelopment"]}
    assert digest.send_due()["sent"] == 1
    assert "[New homes]" in mailoutbox[0].body and "New homes</span>" in mailoutbox[0].alternatives[0][0]

    # No targets chosen: every permit, each labelled with all the targets it fits.
    u.digest.targets = []
    u.digest.last_sent_at = None
    u.digest.save()
    everything = {p.record_id: p.target_labels for p in digest.permits_for(u.digest, timezone.now())}
    assert everything["HVAC-1"] == ["HVAC permits"]
    assert "Commercial build-outs" in everything["TI-1"]


def test_preferences_save_targets(client):
    u = factories.user()
    client.force_login(u)
    page = client.get(reverse("digests:preferences")).content.decode()
    assert "Leads I want" in page and "Commercial build-outs" in page
    resp = client.post(
        reverse("digests:preferences"),
        {
            "is_enabled": "on",
            "frequency": "daily",
            "jurisdictions": ["City of Atlanta, GA"],
            "targets": ["pools", "hvac"],
        },
    )
    assert resp.status_code == 302
    u.digest.refresh_from_db()
    assert u.digest.targets == ["pools", "hvac"]


def test_mailing_address_in_the_footer_and_warned_about_when_missing(mailoutbox, settings):
    from digests.checks import mailing_address

    settings.MAILING_ADDRESS = "123 Main St, Atlanta, GA 30303"
    u = factories.user("pay@example.com", active=True)
    backdate(u.digest, timezone.now() - timedelta(days=1))
    factories.permit("BB-1")
    digest.send_due()
    assert "123 Main St, Atlanta, GA 30303" in mailoutbox[0].body
    assert "123 Main St, Atlanta, GA 30303" in mailoutbox[0].alternatives[0][0]

    settings.DEBUG = False
    settings.MAILING_ADDRESS = ""
    assert [w.id for w in mailing_address(None)] == ["digests.W001"]
    settings.MAILING_ADDRESS = "x"
    assert mailing_address(None) == []


def test_jurisdiction_choices_reads_names_not_every_permit():
    """Permit's default ordering must not leak into SELECT DISTINCT (that loaded the whole permits table)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from digests.models import _jurisdiction_choices

    with CaptureQueriesContext(connection) as q:
        _jurisdiction_choices()
    distinct = [x["sql"] for x in q.captured_queries if "DISTINCT" in x["sql"]]
    assert distinct and all("opened_date" not in sql and "record_id" not in sql for sql in distinct)


def test_jurisdiction_choices_are_cached_until_the_next_ingest(django_assert_num_queries):
    from django.core.cache import cache

    from digests.models import JURISDICTION_CHOICES_CACHE, jurisdiction_choices
    from records.management.commands.ingest_permits import Command

    first = jurisdiction_choices()
    with django_assert_num_queries(0):  # served from the cache, no permits query
        assert jurisdiction_choices() == first
    Command()._warm_pages()
    assert cache.get(JURISDICTION_CHOICES_CACHE) is None


@pytest.mark.parametrize(
    "areas, ok",
    [
        (["City of Atlanta, GA"], True),
        (["District of Columbia, DC", "Arlington County, VA", "Prince George's County, MD"], True),  # one metro
        (["Arlington County, VA", "City of Norfolk, VA"], False),  # one state, two metros
        (["District of Columbia, DC", "City of Norfolk, VA"], False),
    ],
)
def test_areas_must_be_in_one_metro(areas, ok, monkeypatch):
    import permits.metros
    from digests.forms import one_metro

    metro = {
        "City of Atlanta, GA": "atlanta",
        "District of Columbia, DC": "washington",
        "Arlington County, VA": "washington",
        "Prince George's County, MD": "washington",
        "City of Norfolk, VA": "virginia-beach",
    }
    monkeypatch.setattr(permits.metros, "jurisdiction_map", lambda: metro)
    assert one_metro(areas) is ok


def test_area_choices_are_grouped_by_metro(monkeypatch):
    import digests.models
    import permits.metros

    states = [
        ("District of Columbia", [("District of Columbia, DC", "District of Columbia")]),
        ("Georgia", [("City of Atlanta, GA", "City of Atlanta"), ("Gwinnett County, GA", "Gwinnett County")]),
        ("Virginia", [("Arlington County, VA", "Arlington County")]),
    ]
    monkeypatch.setattr(digests.models, "jurisdiction_choices", lambda: states)
    metro = {
        "City of Atlanta, GA": "atlanta",
        "Gwinnett County, GA": "atlanta",
        "District of Columbia, DC": "washington",
        "Arlington County, VA": "washington",
    }
    monkeypatch.setattr(permits.metros, "jurisdiction_map", lambda: metro)
    groups = dict(digests.models.metro_area_choices())
    assert groups["Atlanta"] == [("City of Atlanta, GA", "City of Atlanta"), ("Gwinnett County, GA", "Gwinnett County")]
    # A metro across state lines keeps each area's state.
    assert groups["Washington, DC"] == [
        ("Arlington County, VA", "Arlington County, VA"),
        ("District of Columbia, DC", "District of Columbia, DC"),
    ]


def test_preferences_refuse_areas_in_two_metros(client, monkeypatch):
    import digests.forms

    choices = [("Atlanta", [("City of Atlanta, GA", "Atlanta")]), ("Tampa Bay", [("City of Tampa, FL", "Tampa")])]
    monkeypatch.setattr(digests.forms, "metro_area_choices", lambda: choices)
    u = factories.user()
    client.force_login(u)
    resp = client.post(
        reverse("digests:preferences"),
        {"is_enabled": "on", "frequency": "daily", "jurisdictions": ["City of Atlanta, GA", "City of Tampa, FL"]},
    )
    assert resp.status_code == 200 and "Pick areas in one metro area" in resp.content.decode()
    u.digest.refresh_from_db()
    assert u.digest.jurisdictions == ["City of Atlanta"]
