import os

# base.py reads SECRET_KEY with no default so a misconfigured deploy fails
# loud; CI has no .env file, so seed a throwaway key before importing it.
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
# Overrides a developer's .env, so no test run can send real email.
os.environ["BREVO_API_KEY"] = ""

from .base import *  # noqa: E402,F401,F403

DEBUG = False

ALLOWED_HOSTS = ["testserver", "localhost"]

# Django builds an isolated in-memory SQLite database for the test run from
# this, so the dev db.sqlite3 file itself is never touched.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",  # noqa: F405
    }
}

AUTH_COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Throttle counters live in the cache, which persists across test functions —
# left on, the 10/min "auth" scope makes later login tests intermittently 429.
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_CLASSES": []}  # noqa: F405

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

APPLICATION_NUMBER_PREFIX = "TEST"

# Dummy value used to sign webhook payloads in tests. Real Paystack calls are
# blocked in apps/payments/tests/conftest.py.
PAYSTACK_SECRET_KEY = "sk_test_dummy_secret_for_tests"
PAYSTACK_CURRENCY = "GHS"

# Never let a test reach a real push endpoint, even if a developer's local
# .env has real VAPID keys configured.
VAPID_PUBLIC_KEY = ""
VAPID_PRIVATE_KEY = ""
