from .base import *  # noqa: F401,F403
from .validators import paystack_secret_key

DEBUG = False

# Required in production — no default, so a deploy without it fails at startup
# instead of silently failing payments.
PAYSTACK_SECRET_KEY = paystack_secret_key(
    env("PAYSTACK_SECRET_KEY"), allow_test_keys=env.bool("PAYSTACK_ALLOW_TEST_KEYS", default=False)
)

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

DATABASES = {
    "default": env.db("DATABASE_URL"),
}

# Compressed + hashed filenames (cache-busting) for whitenoise. Requires
# `manage.py collectstatic` to have been run as part of the deploy — the
# manifest this reads doesn't exist until then.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Set only when actually behind a TLS-terminating reverse proxy (nginx,
# a PaaS load balancer, etc.) that sets this header itself — otherwise
# SECURE_SSL_REDIRECT above causes an infinite redirect loop, since Django
# would see every request as plain HTTP even though the client used HTTPS.
if env.bool("BEHIND_TLS_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Enforced secure cookie/transport settings in production.
AUTH_COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# The frontend (Vercel) and backend (PythonAnywhere) are different sites,
# not just different ports like local dev — SameSite=Lax cookies are stored
# fine on a cross-site response but never sent back on the subsequent
# cross-site fetch/XHR calls that follow, so login/register would appear to
# succeed and then silently not persist. CSRF_COOKIE_SAMESITE has no env
# hook elsewhere in the codebase (unlike AUTH_COOKIE_SAMESITE), so it's set
# directly here rather than left on Django's Lax default.
CSRF_COOKIE_SAMESITE = "None"
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"

# SMTP is used only without BREVO_API_KEY (see base.py).
if not BREVO_API_KEY:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST", default="")
    EMAIL_PORT = env.int("EMAIL_PORT", default=587)
    EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
    EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
    EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
    DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default=EMAIL_HOST_USER)
