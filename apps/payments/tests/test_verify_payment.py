import pytest
from django.urls import reverse

from apps.applications.constants import PaymentStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def paid_payment(pending_payment):
    # Already PAID, so VerifyPaymentView returns before calling Paystack —
    # these tests exercise only the access check.
    pending_payment.status = PaymentStatus.PAID
    pending_payment.save(update_fields=["status"])
    return pending_payment


@pytest.mark.parametrize(
    ("who", "expected_status"),
    [
        pytest.param("applicant", 200, id="owner-allowed"),
        pytest.param("other_applicant", 403, id="other-applicant-forbidden"),
        pytest.param("officer", 200, id="registry-officer-allowed"),
    ],
)
def test_verify_payment_access(request, client_for, paid_payment, who, expected_status):
    user = request.getfixturevalue(who)

    response = client_for(user).get(reverse("payment-verify", args=[paid_payment.reference]))

    assert response.status_code == expected_status


def test_verify_without_secret_key_returns_503(client_for, settings, pending_payment):
    settings.PAYSTACK_SECRET_KEY = ""

    response = client_for(pending_payment.application.applicant).get(
        reverse("payment-verify", args=[pending_payment.reference])
    )

    assert response.status_code == 503
