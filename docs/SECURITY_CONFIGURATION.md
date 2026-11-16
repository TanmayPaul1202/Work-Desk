# Security configuration

The project reads settings from process environment variables and loads an
optional `.env` file from the repository root with `python-dotenv`. Existing
process environment variables take precedence. `.env.example` is a reference
and contains no credentials; `.env` is ignored by Git. Debug defaults off, and
production refuses to start without a 50-character secret and exact host list.

## Local development

For local development, explicitly enable Django debug mode, use SQLite, and
accept requests only for `localhost`, `127.0.0.1`, and `[::1]`. Generate a
local random key in PowerShell:

```powershell
$env:DJANGO_DEBUG = 'true'
$env:DJANGO_SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(64))")
$env:DJANGO_ALLOWED_HOSTS = 'localhost,127.0.0.1,[::1]'
python manage.py runserver
```

## Production preparation

Set `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY`, and a comma-separated
`DJANGO_ALLOWED_HOSTS`. A PostgreSQL database can be configured using
`DATABASE_URL` (SSL is required by default) or the legacy `DB_ENGINE`,
`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` variables.
HTTPS redirection and secure
session/CSRF cookies are enabled by default outside debug mode. Set
`DJANGO_CSRF_TRUSTED_ORIGINS` to comma-separated HTTPS origins. HSTS defaults
to one year; enable subdomains only after verifying every subdomain supports
HTTPS.
Set `DJANGO_PUBLIC_BASE_URL` to the canonical HTTPS origin (for example,
`https://your-verified-domain.example`) so canonical links and the sitemap use
the intended host. Do not use the example value as a real deployment domain.
Set `DJANGO_ALLOWED_HOSTS` to the exact hostnames and verify HTTPS termination
at the hosting proxy before enabling HSTS.

Contact delivery requires `DJANGO_CONTACT_EMAIL`, SMTP host/port/user/password,
TLS configuration, and a verified sender in `DJANGO_DEFAULT_FROM_EMAIL`.
Contact messages use Django's mail backend and are not persisted as message
records. The rate limit uses a keyed digest of `REMOTE_ADDR`, with at most three
POST attempts per hour; stale rows are removed whenever the contact page is
accessed. Configure
the web server to provide the actual client address in `REMOTE_ADDR`; the app
does not trust arbitrary forwarded-IP headers. The limit is enforced by the
configured database and works across application workers. Stale rows are
deleted when the contact page is accessed; schedule periodic cleanup if strict
physical deletion timing is required during long periods without visits.

`GA4_MEASUREMENT_ID` and `GOOGLE_SITE_VERIFICATION` are optional. GA4 is not
loaded until a visitor accepts analytics; reject choices are retained in local
storage. Search Console verification is emitted as a meta tag. Configure these
values only with identifiers issued for the verified property.

Production dependencies are listed in `requirements-production.txt`: Gunicorn
serves the WSGI app, WhiteNoise serves compressed hashed static files, and
Psycopg enables PostgreSQL (it is also included in `requirements.txt`). Run `python manage.py collectstatic` during the
image/build or release stage. Uploaded files are served through authenticated
application views; deployments must not expose `MEDIA_ROOT` directly through a
public web server or object-storage bucket. Mount `MEDIA_ROOT` on persistent,
private storage and include it in backups.

For Supabase, copy the connection URI from **Dashboard > Connect > Session
pooler**, replace the password locally, URL-encode reserved password
characters, and place it in `DATABASE_URL`. Add `?sslmode=require` or a
certificate-verifying stronger SSL mode. Production rejects `sslmode=disable`,
`allow`, or `prefer`. Keep the DB on a private
network and install dependencies from `requirements-production.txt`.

`/healthz/` runs a minimal `SELECT 1` against the active database and returns
only `ok` or `unavailable`, without exposing connection details. Demo records
are tagged and the seed command is idempotent; `python manage.py seed_demo --reset`
removes only tagged demo rows and their attached files. The command is
disabled when `DJANGO_DEBUG=false` because its demo accounts use public sample
passwords.

Failed sign-ins are limited to 10 per IP over 15 minutes and privacy requests
to 5 per hour. Contact form attempts have a separate database-backed limit.
Workspace signup uses Supabase Auth with email confirmation. Configure
`SUPABASE_URL`, `SUPABASE_ANON_KEY` (publishable/anon key only), and
`DJANGO_PUBLIC_BASE_URL`; enable email confirmation in Supabase Auth and
allowlist the production callback pattern
`https://your-domain.example/signup/verify/**` in the Supabase project's
redirect URL settings. Replace the example with the canonical HTTPS host.
Do not configure a service-role key in this application.
The pending signup record reserves the workspace slug, expires after one hour,
and contains profile/workspace details but never a password. Retries reuse its
verification token. WorkDesk creates the organization and its initial Admin in
one local database transaction only after the callback confirms the matching
Supabase email. New Supabase-backed accounts are bridged to the existing Django
session system; legacy accounts and debug-only demo accounts retain Django
authentication.

The Free plan limits each workspace to 20 total accounts, including
administrators and managers. Paid seat tiers are not available until billing is
implemented. Workspace administrators can create accounts with any role,
while managers can create member accounts only. User, project, task, and
activity views are scoped to the signed-in user's organization. These counters
store only keyed one-way IP digests. No CORS allowlist is configured, so browser
API access is same-origin. A Content Security Policy is enabled; existing
templates still need inline scripts and styles, so the current policy permits
inline content. Continue escaping every user-controlled value and avoid adding
raw HTML output.

The current milestone still uses one organization per Django user and
application-level tenant scoping. It does not yet add membership-based
workspace switching, RLS policies, invitation flows, first-project onboarding,
or durable Supabase Storage for workspace logos. Do not consider the system
production-ready for multiple independent tenants until those controls and
cross-tenant database tests are implemented.

The checked-in migrations through `accounts.0009_pending_workspace_signup`
and `tasks.0005_project_organization` are local migration history only. Review
the actual Supabase schema and applied migration state, backfill plan, and
backup before running any migration against production. Existing users and
projects are assigned to a single legacy `WorkDesk` organization by the
migrations; review that data before public release. Attachments are
limited to 10 MiB and an extension allowlist; common binary
formats receive basic signature checks. This is not malware scanning. Keep
uploaded files private, use a storage service with access controls, and add
malware scanning if uploads will be accepted from untrusted public users.
