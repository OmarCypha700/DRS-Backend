from .base import *  # noqa: F401,F403

DEBUG = True

ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# SQLite for local development — no external services required.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Relaxed cookie security for plain-HTTP local development.
AUTH_COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

if not BREVO_API_KEY:  # noqa: F405 - base.py picks Brevo when the key is set
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
