# Security configuration

The project reads settings from process environment variables and loads an
optional `.env` file from the repository root with `python-dotenv`. Existing
process environment variables take precedence. `.env.example` is a reference
for local configuration and contains no credentials; `.env` is ignored by Git.

## Local development

The defaults enable Django debug mode, use SQLite, and accept requests for
`localhost`, `127.0.0.1`, and `[::1]`. A development-only secret fallback is
used when `DJANGO_SECRET_KEY` is unset. To set a local key in PowerShell:

```powershell
$env:DJANGO_SECRET_KEY = 'replace-with-a-local-random-value'
python manage.py runserver
```

## Production preparation

Set `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY`, and a comma-separated
`DJANGO_ALLOWED_HOSTS`. A PostgreSQL database can be configured using
`DATABASE_URL` (SSL is required by default) or the legacy `DB_ENGINE`,
`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` variables.
HTTPS redirection and secure
session/CSRF cookies are enabled by default outside debug mode. Set
`DJANGO_CSRF_TRUSTED_ORIGINS` to comma-separated HTTPS origins. HSTS is
disabled until `DJANGO_HSTS_SECONDS` is explicitly set to a suitable value.

Production dependencies are listed in `requirements-production.txt`: Gunicorn
serves the WSGI app, WhiteNoise serves compressed hashed static files, and
Psycopg enables PostgreSQL (it is also included in `requirements.txt`). Run `python manage.py collectstatic` during the
image/build or release stage. Uploaded files are served through authenticated
application views; deployments must not expose `MEDIA_ROOT` directly through a
public web server or object-storage bucket. Mount `MEDIA_ROOT` on persistent,
private storage and include it in backups.

For Supabase, copy the connection URI from **Dashboard > Connect > Session
pooler**, replace the password locally, URL-encode reserved password
characters, and place it in `DATABASE_URL`. Add `?sslmode=require` unless an
explicit stronger SSL mode is already present. Keep the DB on a private
network and install dependencies from `requirements-production.txt`.

`/healthz/` runs a minimal `SELECT 1` against the active database and returns
only `ok` or `unavailable`, without exposing connection details. Demo records
are tagged and the seed command is idempotent; `python manage.py seed_demo
--reset` removes only tagged demo rows and their attached files.

Attachments are limited to 10 MiB and an extension allowlist; common binary
formats receive basic signature checks. This is not malware scanning. Keep
uploaded files private, use a storage service with access controls, and add
malware scanning if uploads will be accepted from untrusted public users.
