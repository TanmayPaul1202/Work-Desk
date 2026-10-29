# WorkDesk

**A clearer way to move team projects forward.** WorkDesk is a Django workspace for planning projects, coordinating tasks, and seeing progress across a team. It combines role-aware dashboards, collaborative Kanban boards, practical analytics, and a private, rule-based productivity assistant.

## Features

- **Role-based workspace:** administrator, project manager, and member dashboards with server-controlled registration roles and permission checks.
- **Projects and tasks:** create and manage projects, assign members, set task priority, category, due dates, and track progress through To Do, In Progress, Review, and Done.
- **Kanban boards:** drag, drop, and reorder permitted tasks; board changes persist to the database.
- **Collaboration:** add task comments, review activity, and submit files or notes to assigned work.
- **Analytics:** dashboards summarize completion, workload, status, priority, category, deadlines, and project activity.
- **Focus Coach:** local keyword and date rules suggest next actions and priorities and create standup summaries. It does not call an external AI service.
- **Search and filters:** find and paginate project and task lists by relevant fields.

## Technology

- Python 3.12+ and Django 5.2
- SQLite for local development; PostgreSQL supported through environment configuration
- Django templates, Bootstrap, custom CSS and JavaScript
- Chart.js for charts and SortableJS for Kanban interactions
- Pillow for image handling
- Gunicorn, WhiteNoise, and Psycopg in `requirements-production.txt`

The project follows Django’s model-template-view pattern. Its main apps are `accounts`, `tasks`, `dashboard`, and `ai_assistant`, under the `config` project package.

## Run locally

Python 3.12 or newer is required. Node.js is not needed. From the repository root:

```bash
python -m venv .venv
```

Activate the environment using the command for your shell, then install the development requirements and initialize the database:

```bash
# macOS / Linux
source .venv/bin/activate
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. Django uses SQLite by default. For local environment-file configuration, copy `.env.example` to `.env`; the latter is ignored by Git and takes effect without overriding variables already set by your shell.

### Demo accounts

`python manage.py seed_demo` creates fictional data and these local demo accounts:

| Username | Password | Role |
| --- | --- | --- |
| `admin` | `demo12345` | Administrator |
| `manager` | `demo12345` | Project manager |
| `member` | `demo12345` | Team member |

Use these only for local exploration. Do not seed demo accounts in a deployed environment. Seeding is idempotent and does not clear existing records. `python manage.py seed_demo --reset` rebuilds only records explicitly marked as demo data.

## Configuration and deployment

Settings are read from process environment variables, with an ignored local `.env` file supported for development. To connect to Supabase, open your project dashboard, choose **Connect**, select **Session pooler**, copy its URI connection string, and replace the password placeholder locally. Percent-encode reserved characters in the password. Put the complete value in `DATABASE_URL` in `.env` and add `?sslmode=require` (or preserve an existing SSL query parameter). Do not paste credentials into source files, commit `.env`, or send the connection string in chat. With `DATABASE_URL` empty or unset, Django keeps using the local SQLite fallback.

Install production dependencies and prepare the database and static files:

```bash
python -m pip install -r requirements-production.txt
python manage.py migrate --noinput
python manage.py collectstatic --noinput
gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
```

The repository includes a `Dockerfile` and a database readiness endpoint at `/healthz/`. The image build and a live PostgreSQL deployment have not been verified in this environment. Uploaded files must remain private; do not expose the configured media directory as a public static directory. See [security and deployment configuration](docs/SECURITY_CONFIGURATION.md) for details.

## Security

Public sign-up assigns the member role server-side. Administrative role changes are restricted to authorized administrators, and data access is scoped by role and object permissions. Attachments are limited to 10 MiB, checked against an extension allowlist with basic signature checks for common binary formats, and downloaded through authenticated, permission-checked views. This validation is not malware scanning.

Keep production secrets in the deployment platform’s secret store, use HTTPS, keep the database private, and persist and back up private media storage. Review deployment-specific settings before launch.

## Tests and checks

Run the Django test suite and consistency checks from the repository root:

```bash
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

The tests cover registration and role boundaries, object permissions, task and project workflows, board ordering, assistant data scope, and upload/download behavior.

## Project layout

```text
accounts/       users, roles, authentication, account views
tasks/          projects, tasks, comments, attachments, activity
dashboard/      role-specific dashboards and analytics
ai_assistant/   local rule-based Focus Coach
config/         Django settings, URLs, WSGI, health endpoint
templates/      Django HTML templates
static/         styles, scripts, and bundled front-end libraries
docs/           security and deployment configuration
report/         supplementary project report document
```

The available `docs/thumbnail.png` is a legacy promotional graphic rather than a screenshot of the current WorkDesk interface, so it is not presented as a product preview. The DOCX in `report/` contains unfilled academic placeholders and is not a verified report of this customized application.
