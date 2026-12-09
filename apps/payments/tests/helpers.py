import hashlib
import hmac
import json

from django.conf import settings
from django.urls import reverse


def charge_data(payment, **overrides):
    """The `data` object of a Paystack charge event for this payment."""
    data = {
        "id": 4099260516,
        "reference": payment.reference,
        "status": "success",
        "amount": int(payment.amount * 100),
        "currency": payment.currency,
        "paid_at": "2026-11-28T10:00:00.000Z",
        "gateway_response": "Successful",
    }
    data.update(overrides)
    return data


def sign(body, secret=None):
    secret = settings.PAYSTACK_SECRET_KEY if secret is None else secret
    return hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()


def post_webhook(client, payload, *, secret=None):
    """POSTs payload signed the way Paystack signs it: HMAC-SHA512 of the raw
    body with the secret key (the configured one unless `secret` is given)."""
    body = json.dumps(payload).encode()
    return client.post(
        reverse("payment-webhook"),
        data=body,
        content_type="application/json",
        headers={"X-Paystack-Signature": sign(body, secret)},
    )
