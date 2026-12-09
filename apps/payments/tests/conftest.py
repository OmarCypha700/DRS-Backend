from decimal import Decimal

import pytest

from apps.core.factories import ApplicationFactory, ApplicationItemFactory, PaymentFactory


@pytest.fixture(autouse=True)
def no_paystack_network(monkeypatch):
    """Any test that reaches the real Paystack API is a bug in the test."""

    class _FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        def __getattr__(self, name):
            raise AssertionError(f"Test tried to call Paystack ({name}) over the network.")

    monkeypatch.setattr("apps.payments.views.PaystackClient", _FailingClient)


@pytest.fixture
def priced_draft(applicant):
    application = ApplicationFactory(applicant=applicant, total_amount=Decimal("50.00"))
    ApplicationItemFactory(application=application)
    return application


@pytest.fixture
def pending_payment(priced_draft):
    """A priced DRAFT application with a PENDING payment — the state an
    application is in after "Pay and Submit" but before Paystack confirms."""
    return PaymentFactory(application=priced_draft)
