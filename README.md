# WorkDesk

### A clearer way to move team projects forward.

WorkDesk is a workspace for planning projects, coordinating tasks, collaborating with teammates, and tracking progress. It brings together role-based dashboards, Kanban boards, project analytics, and a private, rule-based productivity assistant in one responsive application.

## Features

- **Role-based dashboards:** Separate experiences for administrators, project managers, and team members, with server-controlled registration roles and permission checks.
- **Project management:** Create projects, manage membership, assign work, and track progress.
- **Task management:** Set priorities, categories, deadlines, assignees, and estimated effort.
- **Kanban boards:** Move and reorder tasks across To Do, In Progress, Review, and Done, with database persistence.
- **Team collaboration:** Add comments, review activity history, and submit files or notes to assigned tasks.
- **Project analytics:** Explore task completion, workload, status, priority, category, and deadline summaries.
- **Focus Coach:** A local, rule-based assistant that suggests priorities, interprets supported natural-language dates, and generates standup summaries without requiring an external AI API.
- **Search and filters:** Find and paginate project and task lists using relevant fields.
- **Responsive interface:** Custom Django templates, CSS, and JavaScript designed for desktop, tablet, and mobile screens.

## Technology Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12+, Django 5.2 |
| Database | SQLite for local development; PostgreSQL through environment configuration |
| Frontend | Django Templates, Bootstrap, custom CSS and JavaScript |
| Charts | Chart.js |
| Drag and drop | SortableJS |
| Image handling | Pillow |
| Production | Gunicorn, WhiteNoise, Psycopg |

WorkDesk follows Django's model-template-view architecture. Its main applications are `accounts`, `tasks`, `dashboard`, and `ai_assistant`, organized under the `config` project package.

## Getting Started

### Prerequisites

- Python 3.12 or newer
- Git (optional)
- A virtual environment
- Node.js is not required for the documented setup

### 1. Create a virtual environment

From the repository root:

```bash
python -m venv .venv
```

Activate it using the command for your operating system.

**Windows PowerShell**

```powershell
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
source .venv/bin/activate
```

### 2. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 2a. Configure local development

Copy `.env.example` to `.env`, then set `DJANGO_DEBUG=true`, a local random
`DJANGO_SECRET_KEY` (at least 50 characters), and local allowed hosts. Do not
reuse a production secret for local development. Production starts with debug
disabled and refuses to start without an explicit secret and exact host list.

### 3. Initialize the database

```bash
python manage.py migrate
```

### 4. Create demo data (optional)

```bash
python manage.py seed_demo
```

The command creates fictional demo users and sample projects, tasks, comments, and activity records. Review the command's behavior before running it against any database containing important data.

### 5. Start the development server

```bash
python manage.py runserver
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) in your browser.

Django uses SQLite by default unless a PostgreSQL connection is configured.

## Demo Accounts

After running the demo-data command, the following local accounts are available, provided the command creates them successfully.

| Username | Password | Role |
|---|---|---|
| `admin` | `demo12345` | Administrator |
| `manager` | `demo12345` | Project Manager |
| `member` | `demo12345` | Team Member |

These credentials are for local development and demonstration only. Never use demo credentials in a public deployment.

## Database Configuration

WorkDesk supports SQLite for local development and PostgreSQL through environment-based configuration.

To configure Supabase PostgreSQL:

1. Open the Supabase project dashboard and select **Connect**.
2. Copy a PostgreSQL connection URI. Use the Session Pooler when the application host cannot reach Supabase's direct database endpoint (for example, many IPv4-only hosts).
3. Replace the URI's password placeholder with the database password from the Supabase project's database settings. URL-encode special characters in the password.
4. Put the complete URI in your local `.env` file as `DATABASE_URL` and require SSL with `?sslmode=require` (or `&sslmode=require` if the URI already has query parameters).
5. Keep `.env` out of version control. `.env.example` is a template and should not contain real credentials.

Example `.env` configuration:

```dotenv
DATABASE_URL="postgresql://postgres.PROJECT_REF:YOUR_URL_ENCODED_DATABASE_PASSWORD@HOST:PORT/postgres?sslmode=require"
```

Use the exact username, host, port, and database shown by Supabase's **Connect** panel; pooler usernames commonly include the project reference. The Supabase project URL and publishable key are for Supabase client APIs. They are not a PostgreSQL connection URI or database password, and this Django application uses PostgreSQL directly through `DATABASE_URL`.

Copy `.env.example` to `.env` if the project provides that template. The application is configured to use SQLite when `DATABASE_URL` is empty or unset, according to the current configuration.

**Important:** Switching the database configuration does not automatically transfer existing SQLite records. Back up the SQLite database and complete a verified data migration before relying on PostgreSQL. After configuring `DATABASE_URL`, apply the repository's Django migrations with `python manage.py migrate --noinput`. Do not run migrations against a production database until its backup and target have been confirmed.

## Production Deployment

The repository includes a `Dockerfile`, production dependencies in `requirements-production.txt`, and a database readiness endpoint at `/healthz/`.

Install production dependencies:

```bash
python -m pip install -r requirements-production.txt
```

Apply database migrations and collect static files:

```bash
python manage.py migrate --noinput
python manage.py collectstatic --noinput
```

The documented Gunicorn startup command is:

```bash
gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
```

Before deploying:

- Configure a strong secret key through environment variables.
- Disable Django debug mode.
- Restrict allowed hosts.
- Enforce HTTPS and secure cookies.
- Use a properly configured production database.
- Configure persistent, private storage for uploaded files.
- Establish database and media backups.
- Review the deployment-specific security settings.

Production settings default to HTTPS redirects, secure session and CSRF cookies,
one year of HSTS, same-origin browser resource policy, and a restrictive Content
Security Policy. Set `DJANGO_BEHIND_TLS_PROXY=true` only when the trusted hosting
proxy terminates TLS and overwrites `X-Forwarded-Proto`; otherwise HTTPS redirect
loops can occur. Keep `DJANGO_HSTS_INCLUDE_SUBDOMAINS=false` until every
subdomain is HTTPS-ready. PostgreSQL URLs use TLS by default and production
rejects URL options that disable or weaken certificate verification. The
application does not enable cross-origin API access; keep the web client and API
on the same origin unless a reviewed CORS policy is deliberately added.

Failed sign-ins are limited to 10 attempts per IP in 15 minutes; signup is
limited to 10 attempts per hour and privacy requests to five per hour, using
keyed one-way IP digests. Contact submissions have their own database-backed
rate limit. Configure the hosting layer to preserve the actual client IP in
`REMOTE_ADDR`; the app does not trust forwarded IP headers by default. Back up
the database, restrict database network access and credentials, and apply the
new `accounts.0005_ratelimitattempt` migration before deployment.

### Progressive Web App

WorkDesk can be installed from supported browsers when served over HTTPS (or from
`localhost` during development). Open the site, sign in as usual, then use the
**Install WorkDesk** button when the browser offers it. In Safari on iPhone or
iPad, use **Share → Add to Home Screen**; in browsers that do not expose an
install prompt, use the browser menu's **Install app** or **Add to Home Screen**
option. Installed launches use the standalone display mode. A waiting app update
is offered through the **Update WorkDesk** button.

The public homepage includes a browser install section. The Google Play and Apple
App Store badges stay marked **Coming soon** until official listings exist. After
publishing the app listings, set `GOOGLE_PLAY_STORE_URL` and
`APPLE_APP_STORE_URL` to their HTTPS listing URLs; the footer links are enabled
only for valid URLs on the official store domains.

The service worker caches public static assets and the standalone offline page.
Authenticated pages, task and project data, forms, uploads, and API requests are
never stored for offline use. Offline mode therefore provides a reconnect page;
it does not support editing or viewing private workspace data without a server
connection. This project currently has no push-subscription or push-delivery
backend, so task assignment and deadline push notifications are not enabled.

The Docker build and a live PostgreSQL deployment have not been verified in the current environment. Verify them before treating the application as production-ready.

For additional guidance, see [`docs/SECURITY_CONFIGURATION.md`](docs/SECURITY_CONFIGURATION.md), if present in the repository.

## Security

WorkDesk is designed to enforce role-based and object-level access controls.

The documented security measures include:

- Server-side role assignment during registration.
- Restricted administrative role changes.
- Permission checks for project and task operations.
- Attachment size and extension restrictions, with basic file-signature checks for supported formats.
- Authenticated and permission-checked attachment downloads.
- Environment-based configuration for sensitive settings.

File validation is not a substitute for malware scanning. Review authorization rules and production settings carefully before making the application publicly accessible.

## Privacy, Terms, and Cookies

Public policy pages, a contact form, and the privacy request/complaint form are available from the footer. Policy acceptance and privacy requests require migration `accounts.0003_user_legal_acceptance_at_and_more`; contact rate limiting requires `accounts.0004_contactratelimit`. Apply both before launch. Existing accounts must accept the current terms on their next sign-in. Back up the target database and confirm its connection before applying migrations with `python manage.py migrate`.

The app uses essential Django session and CSRF cookies. Optional GA4 is configurable and remains unloaded unless a visitor opts in. Configure `DJANGO_PUBLIC_BASE_URL`, `DJANGO_CONTACT_EMAIL`, SMTP settings, and verified Google identifiers using the environment variables documented in `.env.example` and [`docs/SECURITY_CONFIGURATION.md`](docs/SECURITY_CONFIGURATION.md). Bootstrap, Font Awesome, and the display font load from third-party providers; see the Privacy and Cookies policies and [`docs/PRIVACY_AND_RELEASE_REVIEW.md`](docs/PRIVACY_AND_RELEASE_REVIEW.md) for remaining launch checks. These draft policies do not certify legal compliance; confirm the operating entity, contact details, provider terms, retention periods, and applicable law before public or paid use.

## Tests and Code Checks

Run the Django test suite:

```bash
python manage.py test
```

Run Django's configuration checks:

```bash
python manage.py check
```

Check for model changes that lack migrations:

```bash
python manage.py makemigrations --check --dry-run
```

The test suite is intended to cover registration and role boundaries, object permissions, project and task workflows, board ordering, assistant data access, and attachment handling. Actual results should be verified by running the commands above.

## Project Structure

```text
WorkDesk/
├── accounts/        # Users, authentication, profiles, and roles
├── tasks/           # Projects, tasks, comments, attachments, activity
├── dashboard/       # Role-specific dashboards and analytics
├── ai_assistant/    # Local rule-based productivity assistant
├── config/          # Django settings, URLs, WSGI, health endpoint
├── templates/       # Django HTML templates
├── static/          # CSS, JavaScript, and frontend assets
├── docs/            # Security and deployment documentation
├── report/          # Supplementary project report
├── manage.py
├── requirements.txt
└── requirements-production.txt
```

The exact directory contents may vary by repository version.

## Productivity Assistant

WorkDesk's Focus Coach uses local keyword matching, date calculations, and rule-based scoring to generate suggestions. It can recommend priorities, detect supported categories, estimate effort, interpret supported date expressions, and provide standup or workload summaries.

The assistant does not require an external AI API and should not be described as a trained machine-learning model.

## Project Documentation

Additional project documentation may be available in the `docs/` and `report/` directories.

The current thumbnail is a legacy promotional graphic rather than a verified screenshot of the current interface. Replace it with an actual application screenshot when one is available.

## Project Background and Attribution

WorkDesk is developed from an existing Django task management codebase and is being customized and improved as a portfolio project.

The original repository's reuse and redistribution permissions must be clarified before publishing or commercializing the modified code. Preserve all applicable copyright notices, third-party licenses, and required attribution.

Document your own implementation work and contributions accurately.

## Future Improvements

Potential future enhancements include:

- Expanded automated test coverage.
- More detailed project reporting.
- Improved notification workflows.
- Additional calendar and planning capabilities.
- Verified cloud deployment and monitoring.
- Enhanced accessibility and performance.

---

**Made with ❤️ By Tanmay Paul.**
