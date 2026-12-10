"""Chosen officers inviting, deactivating and restoring officers."""

import re
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.models import RegistryOfficerProfile, User, UserRole
from apps.accounts.officers import OfficerView
from apps.audit.models import AuditLog
from apps.core.factories import DEFAULT_PASSWORD, RegistryOfficerUserFactory
from apps.notifications.models import Notification, NotificationType

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "An0ther-test-passw0rd!"
INVITEE = {"email": "Ama.Mensah@example.test", "first_name": "Ama", "last_name": "Mensah"}


def _signed_in(user, password=DEFAULT_PASSWORD):
    client = Client(enforce_csrf_checks=True)
    response = client.post(
        reverse("auth-login"), {"email": user.email, "password": password}, content_type="application/json"
    )
    assert response.status_code == 200
    return client, response.json()["csrfToken"]


def _post(session, url, **payload):
    client, csrf = session
    return client.post(
        url,
        {"current_password": DEFAULT_PASSWORD, **payload},
        content_type="application/json",
        headers={"X-CSRFToken": csrf},
    )


def _invite(session, **overrides):
    return _post(session, reverse("officer-list"), **{**INVITEE, **overrides})


def _act(session, action, officer, **payload):
    return _post(session, reverse(f"officer-{action}", args=[officer.pk]), **payload)


def _use_emailed_link(message):
    uid, token = re.search(r"uid=([^&]+)&token=([^&\s]+)", message.body).groups()
    return Client().post(
        reverse("auth-password-reset"),
        {"uid": uid, "token": token, "new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        content_type="application/json",
    )


@pytest.fixture
def session(officer):
    """Signed in as an officer chosen to manage officer accounts."""
    officer.can_manage_officers = True
    officer.save(update_fields=["can_manage_officers"])
    return _signed_in(officer)


@pytest.fixture
def colleague(db):
    return RegistryOfficerUserFactory()


def test_an_invited_officer_chooses_their_own_password_and_signs_in(session, mailoutbox):
    response = _invite(session, employee_id="REG-7", department="Records")

    assert response.status_code == 201
    assert response.json()["status"] == "invited"
    invited = User.objects.get(email="ama.mensah@example.test")
    assert invited.role == UserRole.REGISTRY_OFFICER
    assert not invited.has_usable_password()
    assert (invited.registry_officer_profile.employee_id, invited.registry_officer_profile.department) == (
        "REG-7",
        "Records",
    )
    [message] = mailoutbox
    assert message.to == [invited.email]
    assert "expires in 3 days" in message.body

    assert _use_emailed_link(message).status_code == 200

    client, _ = _signed_in(invited, NEW_PASSWORD)
    assert client.get(reverse("auth-me")).json()["role"] == "registry_officer"


def test_the_request_cannot_choose_a_role_or_staff_rights(session):
    asked_for = {"role": "applicant", "is_staff": True, "is_superuser": True, "can_manage_officers": True}

    assert _invite(session, **asked_for).status_code == 201

    invited = User.objects.get(email="ama.mensah@example.test")
    assert invited.role == UserRole.REGISTRY_OFFICER
    assert not invited.is_staff
    assert not invited.is_superuser
    assert not invited.can_manage_officers


def test_an_existing_account_is_never_turned_into_an_officer(session, applicant):
    response = _invite(session, email=applicant.email.upper())

    assert response.status_code == 400
    assert "email" in response.json()["error"]["details"]
    applicant.refresh_from_db()
    assert applicant.role == UserRole.APPLICANT


def test_nothing_is_created_when_the_invitation_cannot_be_sent(session):
    with patch("apps.accounts.officers.send_mail", side_effect=OSError("no mail server")):
        response = _invite(session)

    assert response.status_code == 503
    assert not User.objects.filter(email__iexact=INVITEE["email"]).exists()
    assert RegistryOfficerProfile.objects.count() == 1  # the inviting officer's own
    assert not AuditLog.objects.filter(action="officer_invited").exists()


@pytest.mark.parametrize("action", ["invite", "deactivate"])
def test_changes_need_the_officers_own_password(session, colleague, mailoutbox, action):
    if action == "invite":
        response = _invite(session, current_password="not-it")
    else:
        response = _act(session, action, colleague, current_password="not-it")

    assert response.status_code == 400
    assert "current_password" in response.json()["error"]["details"]
    colleague.refresh_from_db()
    assert colleague.is_active
    assert User.objects.count() == 2
    assert not mailoutbox


def test_only_a_signed_in_officer_with_a_csrf_token_gets_in(applicant, colleague):
    url = reverse("officer-list")
    assert Client().get(url).status_code == 401

    applicant_session = _signed_in(applicant)
    assert applicant_session[0].get(url).status_code == 403
    assert _invite(applicant_session).status_code == 403
    assert _act(applicant_session, "deactivate", colleague).status_code == 403

    client, _ = _signed_in(colleague)
    assert _invite((client, "")).status_code == 403
    assert not User.objects.filter(email__iexact=INVITEE["email"]).exists()


def test_the_list_shows_officers_and_where_each_stands(session, officer, colleague, applicant):
    colleague.is_active = False
    colleague.save()
    _invite(session)

    rows = {row["email"]: row for row in session[0].get(reverse("officer-list")).json()}

    assert applicant.email not in rows
    assert (rows[officer.email]["status"], rows[officer.email]["is_you"]) == ("active", True)
    assert rows[officer.email]["can_manage_officers"]
    assert not rows[colleague.email]["can_manage_officers"]
    assert rows[colleague.email]["status"] == "deactivated"
    assert rows["ama.mensah@example.test"]["status"] == "invited"


def test_deactivating_ends_the_officers_sessions(session, colleague):
    client, csrf = _signed_in(colleague)

    assert _act(session, "deactivate", colleague).status_code == 200

    assert client.get(reverse("auth-me")).status_code == 401
    assert client.post(reverse("auth-refresh"), headers={"X-CSRFToken": csrf}).status_code == 401


def test_restoring_access_needs_a_new_password_from_a_new_link(session, colleague, mailoutbox):
    client, csrf = _signed_in(colleague)
    _act(session, "deactivate", colleague)

    response = _act(session, "reactivate", colleague)

    assert response.status_code == 200
    assert response.json()["status"] == "invited"
    # Neither the old session nor the old password comes back with the account.
    assert client.get(reverse("auth-me")).status_code == 401
    assert client.post(reverse("auth-refresh"), headers={"X-CSRFToken": csrf}).status_code == 401
    colleague.refresh_from_db()
    assert not colleague.check_password(DEFAULT_PASSWORD)
    assert _use_emailed_link(mailoutbox[-1]).status_code == 200
    _signed_in(colleague, NEW_PASSWORD)


def test_an_invitation_can_be_sent_again_until_a_password_is_set(session, colleague, mailoutbox):
    _invite(session)
    invited = User.objects.get(email="ama.mensah@example.test")

    assert _act(session, "resend", invited).status_code == 200
    assert [message.to for message in mailoutbox] == [[invited.email]] * 2

    assert _act(session, "resend", colleague).status_code == 400
    assert len(mailoutbox) == 2


def test_nobody_can_change_their_own_access(session, officer):
    assert _act(session, "deactivate", officer).status_code == 400
    officer.refresh_from_db()
    assert officer.is_active


def test_officers_not_chosen_can_see_the_list_but_change_nothing(colleague, mailoutbox):
    other = RegistryOfficerUserFactory()
    plain = _signed_in(colleague)

    assert plain[0].get(reverse("officer-list")).status_code == 200
    assert _invite(plain).status_code == 403
    for action in ("resend", "deactivate", "reactivate"):
        assert _act(plain, action, other).status_code == 403

    other.refresh_from_db()
    assert other.is_active
    assert not User.objects.filter(email__iexact=INVITEE["email"]).exists()
    assert not mailoutbox


def test_removing_the_permission_applies_to_a_signed_in_officer_at_once(session, officer):
    officer.can_manage_officers = False
    officer.save(update_fields=["can_manage_officers"])

    assert _invite(session).status_code == 403


def test_officers_cannot_choose_themselves(colleague):
    client, csrf = _signed_in(colleague)

    client.patch(
        reverse("profile"),
        {"first_name": "Still", "can_manage_officers": True},
        content_type="application/json",
        headers={"X-CSRFToken": csrf},
    )

    colleague.refresh_from_db()
    assert colleague.first_name == "Still"
    assert not colleague.can_manage_officers


@pytest.mark.parametrize("protection", ["is_staff", "is_superuser", "can_manage_officers"])
def test_admins_and_other_managers_are_left_to_django_admin(session, colleague, protection):
    setattr(colleague, protection, True)
    colleague.save()

    assert _act(session, "deactivate", colleague).status_code == 404
    colleague.refresh_from_db()
    assert colleague.is_active


def test_applicants_cannot_be_reached_through_officer_actions(session, applicant):
    assert _act(session, "deactivate", applicant).status_code == 404
    applicant.refresh_from_db()
    assert applicant.is_active


def test_changes_are_audited_and_announced_to_the_other_officers(
    session, officer, colleague, django_capture_on_commit_callbacks
):
    third = RegistryOfficerUserFactory()

    with django_capture_on_commit_callbacks(execute=True):
        _act(session, "deactivate", colleague)

    entry = AuditLog.objects.get(action="officer_deactivated")
    assert (entry.user, entry.object_id, entry.changes) == (officer, str(colleague.id), {"email": colleague.email})
    notices = Notification.objects.filter(notification_type=NotificationType.STAFF_CHANGE)
    assert [notice.recipient for notice in notices] == [third]
    assert officer.email in notices[0].message
    assert DEFAULT_PASSWORD not in notices[0].message


def test_changes_are_rate_limited_but_listing_is_not(session, monkeypatch):
    # The test settings switch throttling off, so put it back for this view.
    monkeypatch.setattr(OfficerView, "throttle_classes", [ScopedRateThrottle])
    cache.clear()
    limit = int(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["auth"].split("/")[0])

    listings = {session[0].get(reverse("officer-list")).status_code for _ in range(limit + 1)}
    guesses = [_invite(session, current_password="guess").status_code for _ in range(limit + 1)]
    cache.clear()

    assert listings == {200}
    assert guesses == [400] * limit + [429]


def test_the_permission_is_granted_in_django_admin(admin_client, colleague):
    change = admin_client.get(reverse("admin:accounts_user_change", args=[colleague.pk]))
    add = admin_client.get(reverse("admin:accounts_user_add"))

    assert 'name="can_manage_officers"' in change.content.decode()
    assert 'name="can_manage_officers"' in add.content.decode()
