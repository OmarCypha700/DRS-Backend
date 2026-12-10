import pytest
from django.urls import reverse

from apps.applications.constants import PaymentStatus
from apps.payments.models import Payment

pytestmark = pytest.mark.django_db


@pytest.fixture
def fake_paystack(monkeypatch):
    """Records what would have been sent to Paystack's initialize endpoint."""
    calls = []

    class _FakeClient:
        def __init__(self, secret_key):
            calls.append({"secret_key": secret_key})

        def initialize_transaction(self, **kwargs):
            calls[-1].update(kwargs)
            return {"authorization_url": "https://checkout.paystack.test/abc", "reference": kwargs["reference"]}

    monkeypatch.setattr("apps.payments.views.PaystackClient", _FakeClient)
    return calls


def _initialize(client_for, application):
    return client_for(application.applicant).post(
        reverse("payment-initialize"), {"application_id": str(application.id)}, format="json"
    )


def test_initialize_uses_configured_key_and_currency(client_for, settings, priced_draft, fake_paystack):
    settings.PAYSTACK_CURRENCY = "USD"

    response = _initialize(client_for, priced_draft)

    assert response.status_code == 200
    assert response.json()["authorization_url"] == "https://checkout.paystack.test/abc"
    payment = Payment.objects.get(application=priced_draft)
    assert payment.status == PaymentStatus.PENDING
    assert payment.currency == "USD"
    assert fake_paystack == [
        {
            "secret_key": settings.PAYSTACK_SECRET_KEY,
            "email": priced_draft.applicant.email,
            "amount": payment.amount,
            "currency": "USD",
            "reference": payment.reference,
            "callback_url": f"{settings.FRONTEND_URL}/payments/callback",
            "metadata": {"application_id": str(priced_draft.id)},
        }
    ]
    # The secret must never be echoed back to the browser.
    assert settings.PAYSTACK_SECRET_KEY not in response.content.decode()


def test_a_draft_holding_a_hidden_document_cannot_be_paid_for(client_for, priced_draft, fake_paystack):
    document_type = priced_draft.items.get().document_type
    document_type.is_active = False
    document_type.save()

    response = _initialize(client_for, priced_draft)

    assert response.status_code == 400
    # The web app shows exactly this message to the applicant.
    assert document_type.name in response.json()["error"]["message"]
    assert fake_paystack == []
    assert not Payment.objects.exists()


def test_initialize_without_secret_key_returns_503_and_creates_no_payment(client_for, settings, priced_draft):
    settings.PAYSTACK_SECRET_KEY = ""

    response = _initialize(client_for, priced_draft)

    assert response.status_code == 503
    assert not Payment.objects.exists()


def test_cannot_initialize_payment_for_someone_elses_application(client_for, other_applicant, priced_draft):
    response = client_for(other_applicant).post(
        reverse("payment-initialize"), {"application_id": str(priced_draft.id)}, format="json"
    )

    assert response.status_code == 404
    assert not Payment.objects.exists()
