import requests

PAYSTACK_BASE_URL = "https://api.paystack.co"
REQUEST_TIMEOUT_SECONDS = 15


class PaystackError(Exception):
    def __init__(self, message, response_data=None):
        super().__init__(message)
        self.response_data = response_data


def to_subunit(amount) -> int:
    """Paystack charges in the currency's smallest unit (e.g. pesewas for GHS)."""
    return int(round(amount * 100))


def from_subunit(subunit_amount) -> float:
    return subunit_amount / 100


class PaystackClient:
    """Thin wrapper over the two Paystack endpoints this system needs.
    Instantiated per-request with the calling institution's own secret key —
    never a global/shared key, since Paystack credentials are institution-owned.
    """

    def __init__(self, secret_key):
        self._secret_key = secret_key

    def _headers(self):
        return {"Authorization": f"Bearer {self._secret_key}", "Content-Type": "application/json"}

    def initialize_transaction(self, *, email, amount, currency, reference, callback_url, metadata=None):
        response = requests.post(
            f"{PAYSTACK_BASE_URL}/transaction/initialize",
            json={
                "email": email,
                "amount": to_subunit(amount),
                "currency": currency,
                "reference": reference,
                "callback_url": callback_url,
                "metadata": metadata or {},
            },
            headers=self._headers(),
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        return self._parse(response)

    def verify_transaction(self, reference):
        response = requests.get(
            f"{PAYSTACK_BASE_URL}/transaction/verify/{reference}",
            headers=self._headers(),
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        return self._parse(response)

    @staticmethod
    def _parse(response):
        try:
            payload = response.json()
        except ValueError:
            raise PaystackError("Paystack returned a non-JSON response.")

        # Paystack's top-level "status" is a boolean ("did the API call
        # succeed") — distinct from the nested data.status string
        # ("success"/"failed"/"abandoned", the actual transaction outcome).
        if not payload.get("status"):
            raise PaystackError(payload.get("message", "Paystack request failed."), response_data=payload)
        return payload["data"]
