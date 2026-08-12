# Document Request System — Backend

Django + Django REST Framework API for the Document Request System (DRS): a
multi-institution SaaS for requesting, paying for, and tracking official
school documents (transcripts, certificates, letters).

## Tech stack

- Django 5.2 (LTS), Django REST Framework
- `django-unfold` admin theme
- JWT authentication via HttpOnly cookies (`djangorestframework-simplejwt`)
- SQLite for local development, PostgreSQL in production
- Paystack for payments
- Web Push notifications (`pywebpush`, VAPID)
- `django-filter`, `openpyxl` (report exports), `whitenoise` (prod static files)

## Project layout

```
apps/
  core/            base model classes, pagination, permissions, health check
  institutions/    Institution (the multi-tenancy boundary)
  accounts/        custom User, applicant/registry profiles, cookie-JWT auth
  documents/       DocumentType (Super Admin-managed pricing)
  applications/    Application/ApplicationItem/StatusHistory, reports, exports
  payments/        PaystackConfig, Payment, Paystack integration
  notifications/   Notification, PushSubscription + in-app/email/web-push delivery
  audit/           AuditLog (payment events)
config/
  settings/        base.py (shared) + dev.py / prod.py
```

## Local setup

```bash
python -m venv venv
./venv/Scripts/activate          # Windows; use `source venv/bin/activate` on macOS/Linux
pip install -r requirements/dev.txt
cp .env.example .env             # then fill in SECRET_KEY at minimum
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Generate a `SECRET_KEY` with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Development uses SQLite (`db.sqlite3`) — no external database or Docker
required. `DJANGO_SETTINGS_MODULE` defaults to `config.settings.dev` via
`manage.py`.

### Seeding an institution

The system is multi-tenant, but registration always joins the sole *active*
`Institution`. Create one (and a `DocumentType` or two) via Django Admin at
`/admin/`, or via `manage.py shell`. Registry officers are **provisioned via
Django Admin only** — there is no self-registration path for that role, by
design.

### Paystack

Payments are institution-owned: create a `PaystackConfig` row per
institution via Django Admin with that institution's Paystack **test** keys.
There is no global Paystack key in settings.

### Web Push

Generate a VAPID key pair per environment (dev and prod need their own —
rotating them invalidates every existing `PushSubscription`):

```bash
python -c "from py_vapid import Vapid02; v = Vapid02(); v.generate_keys(); print(v.private_pem().decode()); print(v.public_pem().decode())"
```

Set `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` / `VAPID_ADMIN_EMAIL`. The
frontend's `NEXT_PUBLIC_VAPID_PUBLIC_KEY` must match `VAPID_PUBLIC_KEY` here.

### Admin

`/admin/` uses the `django-unfold` theme (configured via `UNFOLD` in
`config/settings/base.py`). Requires Django 5.1+ — Unfold's `{% component %}`
tag hits [Django #35417](https://code.djangoproject.com/ticket/35417) (an
unflattenable `context.new()`) on Django 5.0.x, which was only fixed starting
in 5.1.

## Environment variables

See `.env.example` for the full list. Notable ones:

| Variable | Used by | Notes |
|---|---|---|
| `SECRET_KEY` | both | **Required**, no insecure fallback — startup fails without it |
| `DJANGO_SETTINGS_MODULE` | both | `config.settings.dev` locally, `config.settings.prod` in production |
| `DATABASE_URL` | prod only | PostgreSQL connection string |
| `ALLOWED_HOSTS` | prod only | comma-separated |
| `CORS_ALLOWED_ORIGINS` / `CSRF_TRUSTED_ORIGINS` | both | the frontend's origin(s) |
| `FRONTEND_URL` | both | used to build links in emails (password reset, etc.) |
| `BEHIND_TLS_PROXY` | prod only | set `True` only if a reverse proxy terminates TLS in front of Django — enables `SECURE_PROXY_SSL_HEADER` |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` / `VAPID_ADMIN_EMAIL` | both | Web Push (see below) |

## Production deployment

```bash
pip install -r requirements/prod.txt
export DJANGO_SETTINGS_MODULE=config.settings.prod
python manage.py migrate
python manage.py collectstatic --noinput
gunicorn config.wsgi:application
```

- **Static files** (including Django Admin's CSS/JS) are served by
  `whitenoise` directly from the WSGI process — `collectstatic` must run as
  part of every deploy, or static assets will 404.
- **Media files** (institution logos) are stored on local disk
  (`MEDIA_ROOT`) by default. That's fine for a single-server deployment; for
  multi-server/ephemeral-filesystem hosting (most PaaS), swap in
  `django-storages` with an S3-compatible backend — this isn't wired up yet.
- **Logging** uses Django's default (stdout/stderr) — sufficient for
  platforms that capture process output as logs (Render, Railway, Heroku,
  etc.). Add a `LOGGING` dict in `prod.py` if you need structured/shipped logs.
- `GET /api/v1/health/` — unauthenticated, unthrottled, checks DB
  connectivity. Point your load balancer / uptime monitor at it.

## API

All endpoints are under `/api/v1/`. Authentication is cookie-based JWT
(`access_token` / `refresh_token`, both HttpOnly) — never sent in the
response body, never read from `localStorage`. Unsafe requests (`POST`,
`PATCH`, etc.) require an `X-CSRFToken` header matching the `csrftoken`
cookie; call `GET /api/v1/auth/csrf/` once on frontend boot and read the
token from the **response body**, not `document.cookie` — the frontend and
backend are on different domains in production, so JS can never read a
cookie the backend set.
