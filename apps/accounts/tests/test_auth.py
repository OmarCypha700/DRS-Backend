"""Cookie-JWT auth and CSRF, exercised through the real login flow.

Django's test Client skips CSRF checks by default (enforce_csrf_checks=False
sets request._dont_enforce_csrf_checks, which DRF's CSRFCheck honours), so
every client here is built with enforce_csrf_checks=True — otherwise the CSRF
assertions would pass even if enforcement were broken.
"""

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User, UserRole
from apps.core.factories import DEFAULT_PASSWORD

pytestmark = pytest.mark.django_db

ACCESS = settings.AUTH_COOKIE_ACCESS
REFRESH = settings.AUTH_COOKIE_REFRESH


@pytest.fixture
def csrf_client():
    return Client(enforce_csrf_checks=True)


def _login(client, user, password=DEFAULT_PASSWORD):
    return client.post(
        reverse("auth-login"), {"email": user.email, "password": password}, content_type="application/json"
    )


@pytest.fixture
def logged_in(csrf_client, applicant):
    """A client holding real auth cookies, plus the CSRF token the frontend would echo back."""
    response = _login(csrf_client, applicant)
    assert response.status_code == 200
    return csrf_client, response.json()["csrfToken"]


def test_login_sets_httponly_auth_cookies_and_returns_csrf_token(csrf_client, applicant):
    response = _login(csrf_client, applicant)

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == applicant.email
    assert body["csrfToken"]
    for name in (ACCESS, REFRESH):
        assert response.cookies[name].value
        assert response.cookies[name]["httponly"]
    # The tokens must never be readable by frontend JavaScript via the body.
    assert ACCESS not in body and REFRESH not in body


def test_register_creates_an_applicant_with_a_profile_and_logs_them_in(csrf_client):
    response = csrf_client.post(
        reverse("auth-register"),
        {
            "email": "New.Student@Example.test",
            "password": "Unguessable-pass-42",
            "password_confirm": "Unguessable-pass-42",
            "first_name": "Ama",
            "last_name": "Mensah",
        },
        content_type="application/json",
    )

    assert response.status_code == 201
    user = User.objects.get(email="new.student@example.test")
    assert user.role == UserRole.APPLICANT
    assert user.applicant_profile is not None
    assert response.cookies[ACCESS]["httponly"]


def test_login_with_wrong_password_sets_no_cookies(csrf_client, applicant):
    response = _login(csrf_client, applicant, password="wrong-password")

    assert response.status_code == 400
    assert ACCESS not in response.cookies
    assert REFRESH not in response.cookies


def test_protected_endpoint_without_cookie_is_401(csrf_client):
    assert csrf_client.get(reverse("auth-me")).status_code == 401


def test_garbage_access_cookie_is_401_not_500(csrf_client):
    csrf_client.cookies[ACCESS] = "not-a-jwt"

    assert csrf_client.get(reverse("auth-me")).status_code == 401


def test_valid_cookie_authenticates(logged_in, applicant):
    client, _ = logged_in

    response = client.get(reverse("auth-me"))

    assert response.status_code == 200
    assert response.json()["email"] == applicant.email


def test_token_of_deactivated_user_is_rejected(logged_in, applicant):
    client, _ = logged_in
    applicant.is_active = False
    applicant.save(update_fields=["is_active"])

    assert client.get(reverse("auth-me")).status_code == 401


# Two different CSRF enforcement paths: profile PATCH is enforced inside
# CookieJWTAuthentication; logout calls enforce_csrf() explicitly because it
# must work without a valid access cookie.
CSRF_PROTECTED_REQUESTS = [
    pytest.param("patch", "profile", {"first_name": "Changed"}, id="profile-patch-via-authenticator"),
    pytest.param("post", "auth-logout", {}, id="logout-via-explicit-check"),
]


@pytest.mark.parametrize(("method", "url_name", "payload"), CSRF_PROTECTED_REQUESTS)
def test_state_changing_request_without_csrf_header_is_rejected(logged_in, applicant, method, url_name, payload):
    client, _ = logged_in

    response = getattr(client, method)(reverse(url_name), payload, content_type="application/json")

    assert response.status_code == 403
    applicant.refresh_from_db()
    assert applicant.first_name == "Test"


@pytest.mark.parametrize(("method", "url_name", "payload"), CSRF_PROTECTED_REQUESTS)
def test_state_changing_request_with_csrf_header_succeeds(logged_in, method, url_name, payload):
    client, csrf_token = logged_in

    response = getattr(client, method)(
        reverse(url_name), payload, content_type="application/json", headers={"X-CSRFToken": csrf_token}
    )

    assert response.status_code in (200, 204)


def test_logout_revokes_the_refresh_token(logged_in):
    client, csrf_token = logged_in
    old_refresh = client.cookies[REFRESH].value

    logout = client.post(reverse("auth-logout"), headers={"X-CSRFToken": csrf_token})
    assert logout.status_code == 204

    # Replay the pre-logout refresh token, as a stolen cookie would be.
    client.cookies[REFRESH] = old_refresh
    refresh = client.post(reverse("auth-refresh"), headers={"X-CSRFToken": csrf_token})

    assert refresh.status_code == 401
