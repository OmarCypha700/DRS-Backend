"""Validation for settings whose misconfiguration would be silent and costly
(wrong application numbers on official documents, wrong Paystack mode).
Each function raises ImproperlyConfigured so the process refuses to start.
"""

import re

from django.core.exceptions import ImproperlyConfigured

# Application.application_number is max_length=32: PREFIX + "-YYYY-" + 6 digits.
_PREFIX_MAX_LENGTH = 32 - len("-2026-000000")
_PREFIX_RE = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")


def application_number_prefix(value):
    prefix = value.strip().upper()
    if not _PREFIX_RE.fullmatch(prefix) or len(prefix) > _PREFIX_MAX_LENGTH:
        raise ImproperlyConfigured(
            f"APPLICATION_NUMBER_PREFIX must be letters/digits, optionally hyphen-separated, "
            f"at most {_PREFIX_MAX_LENGTH} characters (e.g. TANOSO or DEMO-UNI); got {value!r}."
        )
    return prefix


def paystack_secret_key(value, *, allow_test_keys):
    """Production must run on a live secret key unless test keys are
    explicitly allowed (e.g. a staging deployment). A test key in production
    would let payments "succeed" without any money moving."""
    key = value.strip()
    if key.startswith("pk_"):
        raise ImproperlyConfigured("PAYSTACK_SECRET_KEY is set to a public key (pk_...); use the secret key (sk_...).")
    if not key.startswith(("sk_live_", "sk_test_")):
        raise ImproperlyConfigured("PAYSTACK_SECRET_KEY must be a Paystack secret key (sk_live_... or sk_test_...).")
    if key.startswith("sk_test_") and not allow_test_keys:
        raise ImproperlyConfigured(
            "PAYSTACK_SECRET_KEY is a test key, but this is production. Use the live key, or set "
            "PAYSTACK_ALLOW_TEST_KEYS=True for a non-production deployment."
        )
    return key
