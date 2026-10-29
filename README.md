# WorkDesk

### A clearer way to move team projects forward.

WorkDesk is a Django-based workspace for planning projects, coordinating tasks, collaborating with teammates, and tracking progress. It brings together role-based dashboards, Kanban boards, project analytics, and a private, rule-based productivity assistant in one responsive application.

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

1. Open your Supabase project dashboard.
2. Select **Connect** and choose an appropriate PostgreSQL connection method, such as the Session Pooler.
3. Copy the connection URI and configure its password locally.
4. Place the connection string in your local `.env` file as `DATABASE_URL`.
5. Ensure SSL is required and that `.env` is excluded from Git.

Example `.env` configuration:

```dotenv
DATABASE_URL="YOUR_POSTGRESQL_CONNECTION_URI"
```

Replace the placeholder with your actual connection URI. Never commit credentials or share the URI publicly.

Copy `.env.example` to `.env` if the project provides that template. The application is configured to use SQLite when `DATABASE_URL` is empty or unset, according to the current configuration.

**Important:** Switching the database configuration does not automatically transfer existing SQLite records. Back up the SQLite database and complete a verified data migration before relying on PostgreSQL.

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