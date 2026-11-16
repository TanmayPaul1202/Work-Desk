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

Copy `.env.example` to `.env`. For local development, set `DJANGO_DEBUG=true` and provide a random `DJANGO_SECRET_KEY` and local `DJANGO_ALLOWED_HOSTS` (for example, `localhost,127.0.0.1`). SQLite is used unless `DATABASE_URL` is set.

Initialize the database and start the server:

```bash
python manage.py migrate
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. Optional sample data can be created with `python manage.py seed_demo`.

## Account access

Anyone can create a private workspace. The person who signs up becomes its first administrator. The Free plan allows 20 total accounts, including administrators, managers, and members. Administrators can create accounts and assign roles; managers can create member accounts only. Paid seat tiers are not available until billing is implemented. Workspace users, projects, tasks, and activity are scoped to that workspace. Users sign in with their username or email and password.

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
```

Vercel's deployment hostname is also added to `ALLOWED_HOSTS` automatically. Never commit `.env` or production secrets. Run database migrations against the intended database before release:

```bash
python manage.py migrate --noinput
```

Configure the listed environment variables for every Vercel environment where a deployment is built. The build runs Django's production settings to collect static files, so it requires a valid `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and `DATABASE_URL` even though it does not connect to the database. After deploying, check `/healthz/`; it should return `{"status": "ok"}`.

Uploaded files currently use local filesystem storage. Configure durable external storage before relying on avatars or attachments in a serverless deployment.

## Useful commands

```bash
python manage.py check
python manage.py test
python manage.py collectstatic --noinput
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