# Document Request System — Backend

Django + Django REST Framework API for the Document Request System (DRS), for
requesting, paying for, and tracking official school documents (transcripts,
certificates, letters).

**One deployment per institution.** Each institution runs its own instance
with its own database and its own `.env`; there is no multi-tenancy inside a
deployment.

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
  core/            base model, pagination, permissions, health check
  institutions/    no models — kept only for migration history
  accounts/        custom User, applicant/registry profiles, cookie-JWT auth
  documents/       DocumentType (Super Admin-managed pricing), Program
  applications/    Application/ApplicationItem/StatusHistory, reports, exports
  payments/        Payment, Paystack integration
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

### Seeding data

Create a `DocumentType` or two via Django Admin at `/admin/`. Registry
officers are **provisioned via Django Admin only** — there is no
self-registration path for that role, by design.

### Paystack

The Paystack secret key is read **only** from the environment
(`PAYSTACK_SECRET_KEY`) — it is never stored in the database, shown in the
admin, or returned by the API. Locally, use a test key (`sk_test_...`); with no
key set, payment endpoints return 503. Production refuses to start without a
key, with a public key (`pk_...`) pasted by mistake, or with a test key unless
`PAYSTACK_ALLOW_TEST_KEYS=True` (for staging only).

### Testing

```bash
pytest          # tests + coverage, using config.settings.test
ruff check .    # lint
```

CI (`.github/workflows/ci.yml`) runs both, plus `manage.py check` and a
missing-migrations check, on every push to `main` and every pull request.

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
| `PAYSTACK_SECRET_KEY` | both | **Required in prod** (validated at startup); optional locally |
| `PAYSTACK_CURRENCY` | both | default `GHS` |
| `PAYSTACK_ALLOW_TEST_KEYS` | prod only | `True` only for non-production deployments using `sk_test_` keys |
| `APPLICATION_NUMBER_PREFIX` | both | e.g. `TANOSO` → `TANOSO-2026-000001`; default `APP` |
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

### Upgrading an existing deployment to single-tenant

Deployments created before multi-tenancy was removed store their Paystack
key in the database and derive application numbers from the institution
slug. The upgrade migrations move both to `.env`:

1. **Back up the database.**
2. Add to `.env`:
   - `PAYSTACK_SECRET_KEY` — the deployment's current secret key, from the
     Paystack dashboard.
   - `PAYSTACK_CURRENCY` — only if it isn't `GHS`.
   - `APPLICATION_NUMBER_PREFIX` — the deployment's existing prefix (the part
     before `-2026-…` in its current application numbers, e.g. `DEMO-UNI`),
     so numbering continues instead of restarting.
3. Deploy the new code, run `python manage.py migrate`, and restart. A guard
   migration runs first and refuses to change anything if the database holds
   more than one institution (their data would be merged), if a stored
   Paystack config exists but `PAYSTACK_SECRET_KEY` isn't set, or if
   `PAYSTACK_CURRENCY` doesn't match the stored currency.
4. **Rotate the Paystack secret key** in the Paystack dashboard, put the new
   key in `.env`, and restart: the old key sat in plaintext in the database
   and in every backup of it, so only rotation actually retires it.

- **Static files** (including Django Admin's CSS/JS) are served by
  `whitenoise` directly from the WSGI process — `collectstatic` must run as
  part of every deploy, or static assets will 404.
- **Media files** are stored on local disk
  (`MEDIA_ROOT`) by default. That's fine for a single-server deployment; for
  multi-server/ephemeral-filesystem hosting (most PaaS), swap in
  `django-storages` with an S3-compatible backend — this isn't wired up yet.
- **Logging** uses Django's default (stdout/stderr) — sufficient for
  platforms that capture process output as logs (Render, Railway, Heroku,
  etc.). Add a `LOGGING` dict in `prod.py` if you need structured/shipped logs.
- `GET /api/v1/health/` — unauthenticated, unthrottled, checks DB
  connectivity. Point your load balancer / uptime monitor at it.

## Branding

Each deployment brands itself; nothing about an institution is written into
the code.

- **Names, motto and logo:** Django admin, under Institution → Branding. The
  logo takes PNG, JPEG or WebP up to 2 MB (SVG is refused: it can carry
  script).
- **Colour:** registry officers, in the web app under Settings. Any registry
  officer can change it for everyone; each change is in the audit log.
- Until these are set, the app shows "Document Request System", a built-in
  mark and the default green.
- Frontend pages re-read the branding within a minute of an admin change.

**Deploying this to an existing site**

1. Back end: `pip install -r requirements/base.txt`, `python manage.py
   migrate`, `collectstatic`.
2. Make sure `/media/` is served in production, or an uploaded logo will not
   load. Django does not serve it with `DEBUG` off. On PythonAnywhere, add a
   static files mapping: URL `/media/` to the project's `media` directory.
3. In the admin, enter the institution name and motto and upload the crest
   (the previous one is `public/tanoso.webp` in the frontend repository).
4. Only then deploy the frontend, so the live site never shows the defaults.

The landing page's screenshots keep the colours they were captured in, and the
favicon and installed-app icons do not follow the uploaded logo.

## API

- `GET /api/v1/branding/` is public. `PATCH /api/v1/branding/color/` is for
  registry officers.

All endpoints are under `/api/v1/`. Authentication is cookie-based JWT
(`access_token` / `refresh_token`, both HttpOnly) — never sent in the
response body, never read from `localStorage`. Unsafe requests (`POST`,
`PATCH`, etc.) require an `X-CSRFToken` header matching the `csrftoken`
cookie; call `GET /api/v1/auth/csrf/` once on frontend boot and read the
token from the **response body**, not `document.cookie` — the frontend and
backend are on different domains in production, so JS can never read a
cookie the backend set.
