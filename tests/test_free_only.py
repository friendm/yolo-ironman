import pytest
from django.urls import reverse

from digests import digest
from digests.plans import free_plan

from . import factories

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def free_only(settings):
    settings.PRO_ENABLED = False


def test_pro_is_hidden_from_the_site(client):
    for name in ("home", "free_signup"):
        body = client.get(reverse(name)).content.decode()
        assert "Pro" not in body.replace("Prov", "").replace("Prop", "").replace("Pros", ""), name
        assert reverse("signup") not in body


def test_paid_signup_and_checkout_are_closed(client):
    assert client.get(reverse("signup")).url == reverse("free_signup")
    assert client.get(reverse("billing:subscribe")).url == reverse("free_signup")
    client.force_login(factories.user(active=None))
    assert client.get(reverse("billing:subscribe")).url == reverse("account")
    body = client.get(reverse("account")).content.decode()
    assert "Upgrade" not in body and "month of Pro" not in body


def test_digest_email_has_no_upgrade_pitch():
    user = factories.user(active=None)
    msg = digest.build_email(user.digest, [factories.permit()], free_plan())
    assert "Upgrade" not in msg.body and "Upgrade" not in msg.alternatives[0][0]
    assert "go Pro" not in msg.alternatives[0][0]


def test_existing_subscribers_keep_pro():
    from digests.plans import plan_for

    assert plan_for(factories.user()).paid
