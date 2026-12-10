import pytest
from django.urls import reverse

from apps.applications.constants import ApplicationStatus, PaymentStatus
from apps.applications.models import StatusHistory
from apps.audit.models import AuditLog
from apps.notifications.models import Notification, NotificationType
from apps.payments.models import Payment
from apps.payments.views import _apply_paystack_result

from .helpers import charge_data, post_webhook, sign

pytestmark = pytest.mark.django_db


def _payment_received_count(payment):
    return Notification.objects.filter(
        application=payment.application, notification_type=NotificationType.PAYMENT_RECEIVED
    ).count()


def _charge_success(payment, **overrides):
    return {"event": "charge.success", "data": charge_data(payment, **overrides)}


def test_valid_signature_marks_paid_and_submits_application(client, pending_payment):
    response = post_webhook(client, _charge_success(pending_payment))

    assert response.status_code == 200
    pending_payment.refresh_from_db()
    application = pending_payment.application
    application.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PAID
    assert pending_payment.paystack_transaction_id == "4099260516"
    assert application.payment_status == PaymentStatus.PAID
    assert application.status == ApplicationStatus.SUBMITTED
    assert application.submitted_at is not None
    history = StatusHistory.objects.get(application=application)
    assert (history.from_status, history.to_status) == (ApplicationStatus.DRAFT, ApplicationStatus.SUBMITTED)
    assert _payment_received_count(pending_payment) == 1


def test_signature_from_wrong_secret_is_rejected(client, pending_payment):
    response = post_webhook(client, _charge_success(pending_payment), secret="sk_test_attacker_guess")

    assert response.status_code == 400
    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PENDING
    assert pending_payment.application.status == ApplicationStatus.DRAFT
    assert not StatusHistory.objects.exists()


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="missing"),
        pytest.param({"X-Paystack-Signature": "not-a-signature"}, id="garbage"),
        pytest.param({"X-Paystack-Signature": "é" * 128}, id="non-ascii"),
    ],
)
def test_missing_or_malformed_signature_is_rejected(client, pending_payment, headers):
    response = client.post(
        reverse("payment-webhook"),
        data=_charge_success(pending_payment),
        content_type="application/json",
        headers=headers,
    )

    assert response.status_code == 400
    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PENDING


def test_signed_but_unparseable_body_is_rejected(client):
    body = b"{not json"

    response = client.post(
        reverse("payment-webhook"), data=body, content_type="application/json", headers={"X-Paystack-Signature": sign(body)}
    )

    assert response.status_code == 400


def test_webhook_refuses_to_process_when_secret_key_is_not_configured(client, settings, pending_payment):
    payload = _charge_success(pending_payment)
    signed_with_old_key = settings.PAYSTACK_SECRET_KEY
    settings.PAYSTACK_SECRET_KEY = ""

    response = post_webhook(client, payload, secret=signed_with_old_key)

    # Non-2xx so Paystack retries once the deployment is fixed, instead of
    # the confirmation being lost.
    assert response.status_code == 503
    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PENDING


def test_replayed_webhook_is_applied_only_once(client, pending_payment):
    payload = _charge_success(pending_payment)

    first = post_webhook(client, payload)
    second = post_webhook(client, payload)

    assert first.status_code == second.status_code == 200
    assert StatusHistory.objects.filter(application=pending_payment.application).count() == 1
    assert _payment_received_count(pending_payment) == 1


def test_unknown_reference_is_acknowledged_without_side_effects(client, pending_payment):
    response = post_webhook(client, _charge_success(pending_payment, reference="PAY-DOES-NOT-EXIST"))

    # 200 so Paystack stops retrying a reference this system never issued.
    assert response.status_code == 200
    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PENDING
    assert not StatusHistory.objects.exists()
    assert not Notification.objects.exists()


def test_non_charge_success_event_is_ignored(client, pending_payment):
    response = post_webhook(client, {"event": "charge.dispute.create", "data": charge_data(pending_payment)})

    assert response.status_code == 200
    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PENDING


@pytest.mark.parametrize(
    "overrides",
    [pytest.param({"amount": 100}, id="amount-mismatch"), pytest.param({"currency": "NGN"}, id="currency-mismatch")],
)
def test_mismatched_charge_marks_payment_failed_and_does_not_submit(client, pending_payment, overrides):
    response = post_webhook(client, _charge_success(pending_payment, **overrides))

    assert response.status_code == 200
    pending_payment.refresh_from_db()
    application = pending_payment.application
    application.refresh_from_db()
    assert pending_payment.status == PaymentStatus.FAILED
    assert application.payment_status == PaymentStatus.FAILED
    assert application.status == ApplicationStatus.DRAFT
    assert not StatusHistory.objects.exists()


def test_verify_after_webhook_does_not_reapply_payment(client_for, client, pending_payment):
    """The common real-world order: Paystack's webhook lands first, then the
    applicant's browser returns to the callback page and calls verify."""
    post_webhook(client, _charge_success(pending_payment))

    response = client_for(pending_payment.application.applicant).get(
        reverse("payment-verify", args=[pending_payment.reference])
    )

    assert response.status_code == 200
    assert response.json()["status"] == PaymentStatus.PAID
    assert StatusHistory.objects.filter(application=pending_payment.application).count() == 1
    assert _payment_received_count(pending_payment) == 1


def _stale_copies(payment, n=2):
    """Independent instances loaded before any of them is saved — what two
    request handlers processing deliveries in parallel each hold."""
    return [Payment.objects.get(pk=payment.pk) for _ in range(n)]


def test_concurrent_deliveries_apply_payment_only_once(pending_payment, officer):
    data = charge_data(pending_payment)

    for payment in _stale_copies(pending_payment):
        if payment.status != PaymentStatus.PAID:  # the guard both call sites use; passes for both stale copies
            _apply_paystack_result(payment, data)

    assert _payment_received_count(pending_payment) == 1
    assert StatusHistory.objects.filter(application=pending_payment.application).count() == 1
    assert AuditLog.objects.filter(action="payment.succeeded").count() == 1
    assert Notification.objects.filter(recipient=officer, notification_type=NotificationType.NEW_SUBMISSION).count() == 1


def test_late_failure_cannot_downgrade_a_successful_payment(pending_payment):
    success_view, failure_view = _stale_copies(pending_payment)

    _apply_paystack_result(success_view, charge_data(pending_payment))
    _apply_paystack_result(failure_view, charge_data(pending_payment, status="failed"))

    pending_payment.refresh_from_db()
    application = pending_payment.application
    application.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PAID
    assert failure_view.status == PaymentStatus.PAID  # caller's instance is refreshed, so verify reports the truth
    assert application.payment_status == PaymentStatus.PAID
    assert application.status == ApplicationStatus.SUBMITTED
    assert not AuditLog.objects.filter(action="payment.failed").exists()


def test_success_after_an_earlier_failure_still_applies(pending_payment):
    # e.g. a first card attempt fails, then the applicant retries and pays.
    failure_view, success_view = _stale_copies(pending_payment)

    _apply_paystack_result(failure_view, charge_data(pending_payment, status="failed"))
    _apply_paystack_result(success_view, charge_data(pending_payment))

    pending_payment.refresh_from_db()
    assert pending_payment.status == PaymentStatus.PAID
    assert _payment_received_count(pending_payment) == 1
