# WorkDesk

WorkDesk is a Django application for managing team projects, tasks, collaboration, and progress.

## Features

- Role-based dashboards and access controls
- Projects, tasks, Kanban boards, comments, and activity history
- Project analytics and a rule-based productivity assistant
- Responsive interface and installable progressive web app

## Stack

Python 3.12, Django 5.2, SQLite or PostgreSQL, Django templates, Bootstrap, Chart.js, SortableJS, and WhiteNoise.

## Local development

Create and activate a virtual environment, then install dependencies:

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS/Linux
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env`. You can also keep personal overrides in `.env.local`, which takes precedence over `.env`; variables set in the real environment override both. For local development, set `DJANGO_DEBUG=true` and provide a random `DJANGO_SECRET_KEY` and local `DJANGO_ALLOWED_HOSTS` (for example, `localhost,127.0.0.1`). SQLite is used unless `DATABASE_URL` is set. `manage.py test` always uses SQLite when `DATABASE_URL` only comes from `.env`/`.env.local`, so tests never touch a real database; set it in the environment to test against PostgreSQL.

Initialize the database and start the server:

```bash
python manage.py migrate
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. Optional sample data can be created with `python manage.py seed_demo`.

## Account access

Anyone can create a private workspace. The person who signs up becomes its first administrator. The Free plan allows 20 total accounts, including administrators, managers, and members. Administrators can create accounts and assign roles; managers can create member accounts only. Paid seat tiers are not available until billing is implemented. Workspace users, projects, tasks, and activity are scoped to that workspace. Users sign in with their username or email and password.

### Sign-in uses Supabase Auth

Every account signs in through Supabase Auth; Django never stores new passwords.

- **New accounts** created by an administrator or manager have no password. Supabase emails the person a one-time link to `/account/set-password/`, where they choose one.
- **Forgot password:** the sign-in page links to `/password/forgot/`, which sends Supabase's recovery email to the same page. Signed-in users can use **Change password** on their profile. Administrators can resend an invitation or reset email from the Users page (the envelope icon).
- **Older accounts** that still have a Django password keep working until their owner sets a Supabase password, which retires the Django one. To move everyone over, run `python manage.py invite_unlinked_users --dry-run`, check the list, then run it without `--dry-run`.

Required Supabase project settings (Dashboard > Authentication):

1. **Sign In / Providers > Email:** keep **Confirm email** turned on and **Allow new users to sign up** enabled (invitations create the Supabase user).
2. **URL Configuration > Redirect URLs:** add `https://<your-domain>/account/set-password/` and `https://<your-domain>/signup/verify/` (and the `http://localhost:8000/...` versions for local work).
3. **Emails > SMTP Settings:** configure your own SMTP server. Supabase's built-in mailer only sends a few emails per hour and is meant for testing.

`DJANGO_PUBLIC_BASE_URL` must be set in production; links in these emails point to it.

## Deployment

The repository includes a Dockerfile and supports Django deployment on Vercel. Vercel detects the Django project from `manage.py`; `.python-version` pins Python 3.12. `vercel.json` runs `collectstatic` during the build so WhiteNoise's hashed static-file manifest is available when pages render.

Set these environment variables in Vercel:

```text
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=<unique random secret, at least 50 characters>
DJANGO_ALLOWED_HOSTS=<your-domain>,<your-project>.vercel.app
DATABASE_URL=<PostgreSQL connection URL with sslmode=require>
DJANGO_CSRF_TRUSTED_ORIGINS=https://<your-domain>,https://<your-project>.vercel.app
DJANGO_BEHIND_TLS_PROXY=true
DJANGO_PUBLIC_BASE_URL=https://<your-domain>
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<publishable/anon key>
```

On Vercel, use Supabase's **transaction pooler** connection string (port 6543). WorkDesk detects that port and turns off server-side cursors, and it closes database connections after each request on Vercel (`DJANGO_DB_CONN_MAX_AGE` overrides this). Rate limits read the visitor's address from Vercel's `X-Real-IP` header; on other hosts behind a proxy, set `DJANGO_CLIENT_IP_HEADER` to the header that proxy sets.

Vercel's deployment hostname is also added to `ALLOWED_HOSTS` automatically. Never commit `.env` or production secrets. Run database migrations against the intended database before release:

```bash
python manage.py migrate --noinput
```

Configure the listed environment variables for every Vercel environment where a deployment is built. The build runs Django's production settings to collect static files, so it requires a valid `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and `DATABASE_URL` even though it does not connect to the database. After deploying, check `/healthz/`; it should return `{"status": "ok"}`.

### File uploads (Supabase Storage)

Avatars and task attachments are stored in a private Supabase Storage bucket through its S3-compatible API. Without it, files are saved to `DJANGO_MEDIA_ROOT`, which only works on a server with a persistent disk; on Vercel, uploads are switched off with a message (notes still work).

1. In Supabase, open **Storage**, create a bucket (for example `workdesk-media`), and leave **Public bucket** off.
2. Open **Storage > Settings > S3 connection**, enable it, and note the **endpoint** (`https://<project-ref>.storage.supabase.co/storage/v1/s3`) and **region**.
3. Under **S3 access keys**, create a key pair.
4. Set in Vercel: `SUPABASE_STORAGE_BUCKET`, `SUPABASE_STORAGE_S3_ENDPOINT`, `SUPABASE_STORAGE_S3_REGION`, `SUPABASE_STORAGE_S3_ACCESS_KEY_ID`, `SUPABASE_STORAGE_S3_SECRET_ACCESS_KEY`.

The S3 access keys can read and write every bucket and bypass row-level security, so keep them in server-side environment variables only. Browsers never receive bucket URLs: files are served by WorkDesk's `/media/` view after it checks that the signed-in user may see them.

Vercel limits request bodies to 4.5 MB, so uploads are capped at 4 MB there (`DJANGO_MAX_UPLOAD_MB` changes the cap). Downloads are streamed, so they are not affected by Vercel's response size limit.

Tests always use local storage unless `DJANGO_TEST_REMOTE_STORAGE=true`, so a bucket configured in `.env` is never written to by the test suite.

## Useful commands

```bash
python manage.py check
python manage.py test
python manage.py collectstatic --noinput
python manage.py invite_unlinked_users --dry-run   # list accounts not yet on Supabase Auth
python manage.py cleanup_rate_limits               # prune expired rate-limit rows (optional, e.g. daily)
```

## Continuous integration

GitHub Actions ([.github/workflows/tests.yml](.github/workflows/tests.yml)) runs on every pull request and push to `main`:

- the test suite on **SQLite** and on **PostgreSQL 16**, plus checks that models and migrations are in sync;
- a **production-settings** job that collects hashed static files, runs `check --deploy`, and runs the tests with `DEBUG` off.
- an **upload storage** job that runs the tests against an S3-compatible server (SeaweedFS), the same protocol Supabase Storage uses.

Run the PostgreSQL variant locally with Docker:

```bash
docker run -d --rm --name workdesk-pg -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16-alpine
DATABASE_URL="postgres://postgres:test@127.0.0.1:55432/postgres?sslmode=disable" python manage.py test
```

## Project layout

```text
accounts/       Authentication, profiles, and roles
ai_assistant/   Rule-based productivity assistant
config/         Django settings, URLs, and WSGI/ASGI entry points
dashboard/      Dashboards and analytics
static/         CSS, JavaScript, and images
tasks/          Projects, tasks, comments, and attachments
templates/      Django templates
```
** Made with ❤️ By Tanmay Paul**