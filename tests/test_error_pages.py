import pytest
from django.test import Client

pytestmark = [pytest.mark.django_db, pytest.mark.urls("tests.error_urls")]


@pytest.fixture(autouse=True)
def production(settings):
    settings.DEBUG = False


def test_missing_page_gets_the_branded_404(client):
    response = client.get("/no-such-page/")
    assert response.status_code == 404
    body = response.content.decode()
    assert "We couldn't find that page" in body
    assert 'href="/contractors/' in body  # links back into the site
    assert '<meta name="robots" content="noindex">' in body
    assert "URLconf" not in body  # never Django's technical page


def test_server_error_gets_the_standalone_500():
    client = Client(raise_request_exception=False)
    response = client.get("/test-boom/")
    assert response.status_code == 500
    body = response.content.decode()
    assert "Something went wrong on our end" in body
    assert "deliberate failure" not in body and "Traceback" not in body
    assert "/static/" in body and "site.css" in body


def test_500_template_renders_without_a_request_or_database():
    from django.template import loader

    html = loader.get_template("500.html").render()  # exactly how Django's server_error view renders it
    assert "Something went wrong on our end" in html


def test_forbidden_gets_the_403(client):
    response = client.get("/test-forbidden/")
    assert response.status_code == 403
    assert "You don't have access to this page" in response.content.decode()
    assert "Sign in" in response.content.decode()


def test_bad_request_gets_the_400(client):
    response = client.get("/test-suspicious/")
    assert response.status_code == 400
    assert "didn't look right" in response.content.decode()


def test_unknown_host_gets_a_plain_400_not_a_debug_page(client):
    response = client.get("/", HTTP_HOST="not-our-site.example")
    assert response.status_code == 400
    body = response.content.decode()
    assert "DisallowedHost" not in body and "ALLOWED_HOSTS" not in body


def test_expired_form_gets_the_csrf_page():
    client = Client(enforce_csrf_checks=True)
    response = client.post("/free/", {"email": "a@example.com"})
    assert response.status_code == 403
    assert "That form expired" in response.content.decode()
