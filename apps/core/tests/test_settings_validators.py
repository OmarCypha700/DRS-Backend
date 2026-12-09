import pytest
from django.core.exceptions import ImproperlyConfigured

from config.settings.validators import application_number_prefix, paystack_secret_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("tanoso", "TANOSO"), (" DEMO-UNI ", "DEMO-UNI"), ("UG2", "UG2")],
)
def test_valid_prefixes_are_normalised(raw, expected):
    assert application_number_prefix(raw) == expected


@pytest.mark.parametrize("raw", ["", "-UG", "UG-", "U G", "UG/2026", "A" * 21])
def test_invalid_prefixes_are_rejected(raw):
    with pytest.raises(ImproperlyConfigured):
        application_number_prefix(raw)


def test_live_secret_key_is_accepted():
    assert paystack_secret_key("sk_live_abc123", allow_test_keys=False) == "sk_live_abc123"


def test_test_key_is_rejected_in_production_unless_explicitly_allowed():
    with pytest.raises(ImproperlyConfigured, match="test key"):
        paystack_secret_key("sk_test_abc123", allow_test_keys=False)

    assert paystack_secret_key("sk_test_abc123", allow_test_keys=True) == "sk_test_abc123"


@pytest.mark.parametrize(
    ("raw", "message"),
    [("pk_live_abc123", "public key"), ("abc123", "must be a Paystack secret key"), ("", "must be a Paystack")],
)
def test_wrong_kinds_of_key_are_rejected(raw, message):
    with pytest.raises(ImproperlyConfigured, match=message):
        paystack_secret_key(raw, allow_test_keys=True)
