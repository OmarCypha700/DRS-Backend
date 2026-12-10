from decimal import Decimal

import pytest
from django.urls import reverse

from apps.applications.constants import ApplicationStatus, PaymentStatus
from apps.applications.models import Application, StatusHistory
from apps.core.factories import ApplicationFactory, ApplicationItemFactory
from apps.notifications.models import Notification, NotificationType

pytestmark = pytest.mark.django_db


@pytest.fixture
def make_application(applicant):
    def _make(status=ApplicationStatus.SUBMITTED, **kwargs):
        return ApplicationFactory(applicant=applicant, status=status, **kwargs)

    return _make


def _update_status(client, application, new_status, **extra):
    return client.post(
        reverse("registry-application-update-status", args=[application.id]),
        {"status": new_status, **extra},
        format="json",
    )


# ---------------------------------------------------------------------------
# Registry officer transitions
# ---------------------------------------------------------------------------


def test_officer_transition_records_history_and_notifies_applicant(client_for, officer, make_application):
    application = make_application(ApplicationStatus.SUBMITTED)

    response = _update_status(
        client_for(officer), application, ApplicationStatus.UNDER_REVIEW, remarks="Checking records"
    )

    assert response.status_code == 200
    assert response.json()["status"] == ApplicationStatus.UNDER_REVIEW
    history = StatusHistory.objects.get(application=application)
    assert history.from_status == ApplicationStatus.SUBMITTED
    assert history.to_status == ApplicationStatus.UNDER_REVIEW
    assert history.changed_by == officer
    assert history.remarks == "Checking records"
    assert Notification.objects.filter(
        recipient=application.applicant, notification_type=NotificationType.STATUS_CHANGE
    ).exists()


def test_marking_ready_stamps_completed_at(client_for, officer, make_application):
    application = make_application(ApplicationStatus.UNDER_REVIEW)

    response = _update_status(client_for(officer), application, ApplicationStatus.READY)

    assert response.status_code == 200
    application.refresh_from_db()
    assert application.completed_at is not None


def test_officer_cannot_move_application_back_to_draft(client_for, officer, make_application):
    application = make_application(ApplicationStatus.UNDER_REVIEW)

    response = _update_status(client_for(officer), application, ApplicationStatus.DRAFT)

    assert response.status_code == 400
    application.refresh_from_db()
    assert application.status == ApplicationStatus.UNDER_REVIEW
    assert not StatusHistory.objects.exists()


@pytest.mark.parametrize("terminal", [ApplicationStatus.READY, ApplicationStatus.REJECTED])
def test_terminal_applications_cannot_change_status(client_for, officer, make_application, terminal):
    application = make_application(terminal)

    response = _update_status(client_for(officer), application, ApplicationStatus.UNDER_REVIEW)

    assert response.status_code == 400
    application.refresh_from_db()
    assert application.status == terminal
    assert not StatusHistory.objects.exists()


def test_bulk_update_applies_the_same_transition_rules(client_for, officer, make_application):
    """The bulk path re-implements the loop, so make sure it can't drift from
    the single-item rules (shared validate_status_transition)."""
    movable = make_application(ApplicationStatus.SUBMITTED)
    terminal = make_application(ApplicationStatus.REJECTED)

    response = client_for(officer).post(
        reverse("registry-application-bulk-update-status"),
        {"ids": [str(movable.id), str(terminal.id)], "status": ApplicationStatus.UNDER_REVIEW},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["updated"] == [str(movable.id)]
    assert [f["id"] for f in response.json()["failed"]] == [str(terminal.id)]
    terminal.refresh_from_db()
    assert terminal.status == ApplicationStatus.REJECTED
    assert StatusHistory.objects.filter(application=movable).count() == 1


# ---------------------------------------------------------------------------
# Applicant submit / edit / delete
# ---------------------------------------------------------------------------


def test_applicant_can_submit_free_draft(client_for, applicant, officer, make_application):
    draft = make_application(ApplicationStatus.DRAFT)
    ApplicationItemFactory(application=draft, price=Decimal("0.00"))

    response = client_for(applicant).post(reverse("application-submit", args=[draft.id]))

    assert response.status_code == 200
    draft.refresh_from_db()
    assert draft.status == ApplicationStatus.SUBMITTED
    assert draft.submitted_at is not None
    history = StatusHistory.objects.get(application=draft)
    assert (history.from_status, history.to_status, history.changed_by) == (
        ApplicationStatus.DRAFT,
        ApplicationStatus.SUBMITTED,
        applicant,
    )
    assert Notification.objects.filter(recipient=officer, notification_type=NotificationType.NEW_SUBMISSION).exists()


def test_a_free_draft_holding_a_hidden_document_cannot_be_submitted(client_for, applicant, make_application):
    application = make_application(status=ApplicationStatus.DRAFT, total_amount=Decimal("0.00"))
    item = ApplicationItemFactory(application=application, price=Decimal("0.00"))
    item.document_type.is_active = False
    item.document_type.save()

    response = client_for(applicant).post(reverse("application-submit", args=[application.id]))

    assert response.status_code == 400
    assert item.document_type.name in response.json()["error"]["message"]
    application.refresh_from_db()
    assert application.status == ApplicationStatus.DRAFT
    assert not StatusHistory.objects.exists()


def test_applicant_cannot_submit_draft_without_items(client_for, applicant, make_application):
    draft = make_application(ApplicationStatus.DRAFT)

    response = client_for(applicant).post(reverse("application-submit", args=[draft.id]))

    assert response.status_code == 403
    draft.refresh_from_db()
    assert draft.status == ApplicationStatus.DRAFT


def test_applicant_cannot_skip_payment_on_priced_draft(client_for, applicant, make_application):
    draft = make_application(ApplicationStatus.DRAFT, total_amount=Decimal("50.00"))
    ApplicationItemFactory(application=draft)

    response = client_for(applicant).post(reverse("application-submit", args=[draft.id]))

    assert response.status_code == 403
    draft.refresh_from_db()
    assert draft.status == ApplicationStatus.DRAFT
    assert not StatusHistory.objects.exists()


def test_applicant_cannot_resubmit_or_edit_a_submitted_application(client_for, applicant, make_application):
    application = make_application(ApplicationStatus.SUBMITTED)
    ApplicationItemFactory(application=application, price=Decimal("0.00"))
    client = client_for(applicant)

    resubmit = client.post(reverse("application-submit", args=[application.id]))
    edit = client.patch(
        reverse("application-detail", args=[application.id]), {"subject_full_name": "Changed"}, format="json"
    )

    assert (resubmit.status_code, edit.status_code) == (403, 403)
    application.refresh_from_db()
    assert application.subject_full_name == "Test Subject"


def test_applicant_can_delete_their_draft(client_for, applicant, make_application):
    draft = make_application(ApplicationStatus.DRAFT)

    response = client_for(applicant).delete(reverse("application-detail", args=[draft.id]))

    assert response.status_code == 204
    assert not Application.objects.filter(id=draft.id).exists()


@pytest.mark.parametrize(
    ("status", "payment_status"),
    [
        pytest.param(ApplicationStatus.UNDER_REVIEW, PaymentStatus.PAID, id="under-review"),
        pytest.param(ApplicationStatus.READY, PaymentStatus.PAID, id="ready"),
        pytest.param(ApplicationStatus.REJECTED, PaymentStatus.PAID, id="rejected"),
        pytest.param(ApplicationStatus.SUBMITTED, PaymentStatus.PAID, id="submitted-and-paid"),
    ],
)
def test_applicant_cannot_delete_application_once_processing_or_paid(
    client_for, applicant, make_application, status, payment_status
):
    application = make_application(status, payment_status=payment_status)

    response = client_for(applicant).delete(reverse("application-detail", args=[application.id]))

    assert response.status_code == 403
    assert Application.objects.filter(id=application.id).exists()
