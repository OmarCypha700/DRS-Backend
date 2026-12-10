"""
Base settings shared by every environment.
Environment-specific settings live in dev.py / prod.py.
"""
from datetime import timedelta
from pathlib import Path

import environ
from django.urls import reverse_lazy

from .validators import application_number_prefix, brevo_email

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

# No fallback default: an insecure placeholder here would otherwise let a
# misconfigured production deploy start up silently instead of failing loud.
# Both dev and prod are expected to provide a real key via .env.
SECRET_KEY = env("SECRET_KEY")

DJANGO_APPS = [
    # Must load before django.contrib.admin — this is how unfold overrides
    # the admin's templates/static assets rather than needing its own URLs
    # or a separate AdminSite.
    "unfold",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "corsheaders",
]

LOCAL_APPS = [
    "apps.core",
    # No models any more; kept installed because other apps' historical
    # migrations depend on its migrations.
    "apps.institutions",
    "apps.accounts",
    "apps.documents",
    "apps.applications",
    "apps.payments",
    "apps.notifications",
    "apps.audit",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves STATIC_ROOT directly from the WSGI process — DEBUG=False means
    # Django's staticfiles app no longer auto-serves anything (that's a
    # dev-only convenience), and without this the Django Admin (the only UI
    # the Super Administrator role has) would render completely unstyled in
    # production. Media (user-uploaded files) is a separate concern — see
    # docs/DEVELOPMENT.md for options there.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.CookieJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardResultsSetPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "EXCEPTION_HANDLER": "apps.core.exceptions.custom_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.ScopedRateThrottle",
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "auth": "10/min",
        "branding": "300/min",
        # Generous floors, not a UX-facing limit — normal usage (dashboard
        # polling, paginated lists, bulk actions) sits far under these; this
        # is only meant to blunt scripted abuse of endpoints that don't have
        # a tighter scope of their own.
        "anon": "60/min",
        "user": "300/min",
    },
}

# ---------------------------------------------------------------------------
# Simple JWT
# ---------------------------------------------------------------------------
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("ACCESS_TOKEN_LIFETIME_MINUTES", default=15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("REFRESH_TOKEN_LIFETIME_DAYS", default=7)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    # Tokens carry a fingerprint of the password hash, so changing or resetting
    # a password signs out every session that was opened with the old one.
    "CHECK_REVOKE_TOKEN": True,
}

# ---------------------------------------------------------------------------
# Cookie-based JWT auth configuration (custom, consumed by apps.accounts)
# ---------------------------------------------------------------------------
AUTH_COOKIE_ACCESS = "access_token"
AUTH_COOKIE_REFRESH = "refresh_token"
AUTH_COOKIE_SAMESITE = env("AUTH_COOKIE_SAMESITE", default="Lax")
AUTH_COOKIE_HTTPONLY = True
AUTH_COOKIE_PATH = "/"

# ---------------------------------------------------------------------------
# CORS / CSRF
# ---------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=["http://localhost:3000"])
CORS_ALLOW_CREDENTIALS = True

CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=["http://localhost:3000"])
CSRF_COOKIE_HTTPONLY = False  # frontend JS must read this to send X-CSRFToken
CSRF_HEADER_NAME = "HTTP_X_CSRFTOKEN"

# Used to build links that point back at the frontend (e.g. password reset emails).
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000")

# Each institution runs its own deployment and database, so configuration
# that used to live per-institution in the database now lives in each
# deployment's environment.

# Prefix for application numbers (PREFIX-YYYY-000001). Set it to the prefix
# a deployment already uses so numbering continues where it left off.
APPLICATION_NUMBER_PREFIX = application_number_prefix(env("APPLICATION_NUMBER_PREFIX", default="APP"))

# Paystack. The secret key authenticates API calls and verifies webhook
# signatures, so it is only ever read from the environment — never stored in
# the database, admin, or API responses. Empty here so local dev can run
# without payments; prod.py requires and validates it.
PAYSTACK_SECRET_KEY = env("PAYSTACK_SECRET_KEY", default="")
PAYSTACK_CURRENCY = env("PAYSTACK_CURRENCY", default="GHS")

# ---------------------------------------------------------------------------
# Email. With BREVO_API_KEY set, mail goes out through Brevo in dev and prod.
# Without it, dev.py prints mail to the console and prod.py uses SMTP.
# ---------------------------------------------------------------------------
BREVO_API_KEY = env("BREVO_API_KEY", default="").strip()
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="") or "webmaster@localhost"
# Seconds. A mail server that never answers must fail the request, not hang it.
EMAIL_TIMEOUT = 10
if BREVO_API_KEY:
    brevo_email(BREVO_API_KEY, DEFAULT_FROM_EMAIL)
    EMAIL_BACKEND = "apps.core.mail.BrevoEmailBackend"

# ---------------------------------------------------------------------------
# Web Push (VAPID) — one push identity per deployment. When the private key
# is empty, webpush.py skips sending.
# ---------------------------------------------------------------------------
VAPID_PUBLIC_KEY = env("VAPID_PUBLIC_KEY", default="")
VAPID_PRIVATE_KEY = env("VAPID_PRIVATE_KEY", default="")
VAPID_ADMIN_EMAIL = env("VAPID_ADMIN_EMAIL", default="admin@example.com")

# ---------------------------------------------------------------------------
# Django Admin theme (django-unfold) — Super Administrator's only UI, so
# worth the sidebar being organized by the app groupings below rather than
# unfold's default flat alphabetical model list.
# ---------------------------------------------------------------------------
UNFOLD = {
    # Dotted paths: unfold calls these per request, so a rename shows at once.
    "SITE_TITLE": "apps.core.branding.admin_site_title",
    "SITE_HEADER": "apps.core.branding.admin_site_header",
    "SITE_SUBHEADER": "Administration",
    "SITE_URL": FRONTEND_URL,
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "Overview",
                "separator": True,
                "items": [
                    {"title": "Dashboard", "icon": "dashboard", "link": reverse_lazy("admin:index")},
                ],
            },
            {
                "title": "Accounts",
                "separator": True,
                "items": [
                    {"title": "Users", "icon": "people", "link": reverse_lazy("admin:accounts_user_changelist")},
                    {
                        "title": "Applicant Profiles",
                        "icon": "badge",
                        "link": reverse_lazy("admin:accounts_applicantprofile_changelist"),
                    },
                    {
                        "title": "Registry Officer Profiles",
                        "icon": "verified_user",
                        "link": reverse_lazy("admin:accounts_registryofficerprofile_changelist"),
                    },
                    {"title": "Groups", "icon": "group", "link": reverse_lazy("admin:auth_group_changelist")},
                ],
            },
            {
                "title": "Documents & Applications",
                "separator": True,
                "items": [
                    {
                        "title": "Document Types",
                        "icon": "description",
                        "link": reverse_lazy("admin:documents_documenttype_changelist"),
                    },
                    {
                        "title": "Applications",
                        "icon": "assignment",
                        "link": reverse_lazy("admin:applications_application_changelist"),
                    },
                ],
            },
            {
                "title": "Payments",
                "separator": True,
                "items": [
                    {
                        "title": "Payments",
                        "icon": "payments",
                        "link": reverse_lazy("admin:payments_payment_changelist"),
                    },
                ],
            },
            {
                "title": "Notifications",
                "separator": True,
                "items": [
                    {
                        "title": "Notifications",
                        "icon": "notifications",
                        "link": reverse_lazy("admin:notifications_notification_changelist"),
                    },
                    {
                        "title": "Push Subscriptions",
                        "icon": "notifications_active",
                        "link": reverse_lazy("admin:notifications_pushsubscription_changelist"),
                    },
                ],
            },
            {
                "title": "Institution",
                "separator": True,
                "items": [
                    {"title": "Branding", "icon": "palette", "link": reverse_lazy("admin:core_branding_changelist")},
                ],
            },
            {
                "title": "Audit",
                "separator": True,
                "items": [
                    {
                        "title": "Audit Log",
                        "icon": "history",
                        "link": reverse_lazy("admin:audit_auditlog_changelist"),
                    },
                ],
            },
        ],
    },
}
