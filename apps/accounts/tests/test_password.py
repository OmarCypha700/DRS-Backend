"""Changing and resetting passwords: who can do it, and which sessions survive."""

import pytest
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.test import Client
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.core.factories import DEFAULT_PASSWORD

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "An0ther-test-passw0rd!"
ACCESS = settings.AUTH_COOKIE_ACCESS
REFRESH = settings.AUTH_COOKIE_REFRESH


def _signed_in(user, password=DEFAULT_PASSWORD):
    client = Client(enforce_csrf_checks=True)
    response = client.post(
        reverse("auth-login"), {"email": user.email, "password": password}, content_type="application/json"
    )
    assert response.status_code == 200
    return client, response.json()["csrfToken"]


def _refresh(client, csrf):
    return client.post(reverse("auth-refresh"), headers={"X-CSRFToken": csrf})


def _change(client, csrf, **overrides):
    payload = {
        "current_password": DEFAULT_PASSWORD,
        "new_password": NEW_PASSWORD,
        "new_password_confirm": NEW_PASSWORD,
        **overrides,
    }
    return client.post(
        reverse("auth-password-change"), payload, content_type="application/json", headers={"X-CSRFToken": csrf}
    )


@pytest.mark.parametrize("fixture", ["applicant", "officer"])
def test_either_role_can_change_their_password_and_stays_signed_in(request, fixture):
    user = request.getfixturevalue(fixture)
    client, csrf = _signed_in(user)

    response = _change(client, csrf)

    assert response.status_code == 200
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)
    assert client.get(reverse("auth-me")).status_code == 200
    assert _refresh(client, response.json()["csrfToken"]).status_code == 200


def test_changing_the_password_signs_out_other_sessions(applicant):
    other, other_csrf = _signed_in(applicant)
    # A live session holds a rotated refresh token, not the one login issued.
    assert _refresh(other, other_csrf).status_code == 200
    current, current_csrf = _signed_in(applicant)

    assert _change(current, current_csrf).status_code == 200

    assert other.get(reverse("auth-me")).status_code == 401
    assert _refresh(other, other_csrf).status_code == 401


def test_a_reset_made_anywhere_else_also_signs_sessions_out(applicant):
    client, csrf = _signed_in(applicant)

    applicant.set_password(NEW_PASSWORD)  # what the admin and the emailed reset do
    applicant.save()

    assert client.get(reverse("auth-me")).status_code == 401
    assert _refresh(client, csrf).status_code == 401


def test_the_emailed_reset_still_works(applicant):
    response = Client().post(
        reverse("auth-password-reset"),
        {
            "uid": urlsafe_base64_encode(force_bytes(applicant.pk)),
            "token": default_token_generator.make_token(applicant),
            "new_password": NEW_PASSWORD,
            "new_password_confirm": NEW_PASSWORD,
        },
        content_type="application/json",
    )

    assert response.status_code == 200
    _signed_in(applicant, NEW_PASSWORD)


def test_forgot_password_finds_an_account_saved_with_capitals(applicant, mailoutbox):
    applicant.email = "Ama.Mensah@example.test"
    applicant.save(update_fields=["email"])

    Client().post(reverse("auth-password-forgot"), {"email": "ama.mensah@example.test"}, content_type="application/json")

    assert [message.to for message in mailoutbox] == [["Ama.Mensah@example.test"]]
    # Finding the account for a reset is no use if signing in then misses it.
    _signed_in(User(email="ama.mensah@example.test"))


def test_registering_cannot_duplicate_an_account_that_differs_only_by_capitals(applicant):
    applicant.email = "Ama.Mensah@example.test"
    applicant.save(update_fields=["email"])

    response = Client().post(
        reverse("auth-register"),
        {
            "email": "ama.mensah@example.test",
            "password": NEW_PASSWORD,
            "password_confirm": NEW_PASSWORD,
            "first_name": "Ama",
            "last_name": "Mensah",
        },
        content_type="application/json",
    )

    assert response.status_code == 400
    assert User.objects.count() == 1


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"current_password": "not-my-password"}, "current_password"),
        ({"new_password_confirm": "something-else"}, "new_password_confirm"),
        ({"new_password": "12345678", "new_password_confirm": "12345678"}, "new_password"),
        ({"new_password": DEFAULT_PASSWORD, "new_password_confirm": DEFAULT_PASSWORD}, "new_password"),
    ],
)
def test_a_rejected_change_leaves_the_password_alone(applicant, overrides, field):
    client, csrf = _signed_in(applicant)

    response = _change(client, csrf, **overrides)

    # 400, not 401: the frontend treats 401 as an expired session.
    assert response.status_code == 400
    assert field in response.json()["error"]["details"]
    applicant.refresh_from_db()
    assert applicant.check_password(DEFAULT_PASSWORD)
    assert client.get(reverse("auth-me")).status_code == 200


def test_change_needs_a_session_and_a_csrf_token(applicant):
    payload = {"current_password": DEFAULT_PASSWORD, "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD}
    anonymous = Client().post(reverse("auth-password-change"), payload, content_type="application/json")
    client, _ = _signed_in(applicant)
    forged = client.post(reverse("auth-password-change"), payload, content_type="application/json")

    assert anonymous.status_code == 401
    assert forged.status_code == 403


def test_change_is_audited_without_the_passwords(applicant):
    client, csrf = _signed_in(applicant)

    _change(client, csrf)

    entry = AuditLog.objects.get(action="password_changed")
    assert entry.user == applicant
    assert entry.changes == {}


def test_admin_can_reset_a_users_password(applicant):
    admin = Client()
    admin.force_login(User.objects.create_superuser(email="root@example.test", password=DEFAULT_PASSWORD))

    change_page = admin.get(reverse("admin:accounts_user_change", args=[applicant.pk])).content.decode()
    assert 'href="../password/"' in change_page

    url = reverse("admin:auth_user_password_change", args=[applicant.pk])
    response = admin.post(url, {"password1": NEW_PASSWORD, "password2": NEW_PASSWORD})

    assert response.status_code == 302
    applicant.refresh_from_db()
    assert applicant.check_password(NEW_PASSWORD)


def test_admin_can_still_add_a_user():
    admin = Client()
    admin.force_login(User.objects.create_superuser(email="root@example.test", password=DEFAULT_PASSWORD))

    response = admin.post(
        reverse("admin:accounts_user_add"),
        {"email": "added@example.test", "password1": NEW_PASSWORD, "password2": NEW_PASSWORD, "role": "applicant"},
    )

    assert response.status_code == 302
    assert User.objects.get(email="added@example.test").check_password(NEW_PASSWORD)
