"""
Seed the database with rich, privacy-safe demo data.

    python manage.py seed_demo

Every generated account uses an @example.com email and the placeholder phone
number 0000000000 so no real personal identity is ever exposed. Data is spread
across the last few weeks so all dashboard charts (trend, status, priority,
category, workload) look full and realistic.
"""
import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Organization, Role
from tasks.models import Activity, Attachment, Comment, Project, Task

User = get_user_model()

DEMO_PASSWORD = "demo12345"
PLACEHOLDER_PHONE = "0000000000"

# --- People (all fictional, privacy-safe) ---------------------------------
PEOPLE = [
    # username, first, last, role, job_title, color
    ("admin",   "Alex",  "Morgan",  Role.ADMIN,   "System Administrator", "#e11d48"),
    ("manager", "Priya", "Kapoor",  Role.MANAGER, "Project Manager",      "#6d28d9"),
    ("ryan",    "Ryan",  "Cole",    Role.MANAGER, "Engineering Lead",     "#2563eb"),
    ("member",  "Sam",   "Rivera",  Role.MEMBER,  "Frontend Developer",   "#0d9488"),
    ("noah",    "Noah",  "Bennett", Role.MEMBER,  "Backend Developer",    "#0ea5e9"),
    ("mia",     "Mia",   "Chen",    Role.MEMBER,  "UI/UX Designer",       "#ec4899"),
    ("leo",     "Leo",   "Fernandez", Role.MEMBER, "QA Engineer",         "#f59e0b"),
    ("zoe",     "Zoe",   "Anderson", Role.MEMBER, "DevOps Engineer",      "#22c55e"),
]

PROJECTS = [
    ("Website Redesign", "WEB", "Revamp the marketing site with a fresh, responsive design.", "#6d28d9", "fa-palette"),
    ("Mobile App", "APP", "Build the cross-platform mobile application for iOS and Android.", "#0ea5e9", "fa-mobile-screen-button"),
    ("API Platform", "API", "Design and ship the public REST API and developer docs.", "#0d9488", "fa-server"),
    ("Marketing Campaign", "MKT", "Q3 growth campaign across email, social and content.", "#e11d48", "fa-bullhorn"),
    ("Data Analytics", "DATA", "Internal analytics dashboards and reporting pipeline.", "#f59e0b", "fa-chart-line"),
]

TASK_BANK = {
    "Frontend": ["Design landing page", "Implement drag & drop board", "Build responsive navbar",
                 "Add dark mode toggle", "Create reusable button component", "Fix mobile layout issues",
                 "Polish dashboard animations", "Build signup form UI"],
    "Backend": ["Build API endpoints", "Setup authentication", "Implement task webhooks",
                "Add role-based permissions", "Create notification service", "Optimize query performance",
                "Integrate payment gateway", "Add rate limiting"],
    "Database": ["Create database schema", "Write migration scripts", "Add search indexes",
                 "Design reporting tables", "Set up daily backups", "Normalize user table"],
    "Design": ["Create brand style guide", "Design mobile mockups", "Prototype onboarding flow",
               "Design email templates", "Create icon set"],
    "Testing": ["Write unit tests", "Add end-to-end tests", "Set up CI test pipeline",
                "Regression test release", "Load test the API"],
    "DevOps": ["Configure Docker setup", "Set up CI/CD pipeline", "Add monitoring & alerts",
               "Provision staging server", "Automate deployments"],
    "Docs": ["Write API documentation", "Update README guide", "Create user tutorial",
             "Document release notes"],
    "General": ["Plan sprint backlog", "Team standup notes", "Research competitors",
                "Prepare demo for stakeholders"],
}

COMMENTS = [
    "Looks good, I'll start on this today.",
    "Blocked on the design — waiting for mockups.",
    "Pushed a first version, please review.",
    "Can we bump the priority on this one?",
    "Added tests and everything is green now. ✅",
    "Great work! Merging this in.",
    "Let's discuss the approach in standup.",
    "Updated based on feedback, take another look.",
]

VERBS = [
    ("created task", "fa-plus"),
    ("moved a task forward", "fa-arrows-left-right"),
    ("commented on a task", "fa-comment"),
    ("completed a task", "fa-circle-check"),
    ("updated a task", "fa-pen"),
]


class Command(BaseCommand):
    help = "Seed the database with privacy-safe demo data (users, projects, tasks, charts)."

    def add_arguments(self, parser):
        options = parser.add_mutually_exclusive_group()
        options.add_argument('--reset', action='store_true',
                             help='Replace only records explicitly marked as demo data.')
        options.add_argument('--keep', action='store_true',
                             help='Deprecated compatibility flag; existing demo data is kept by default.')

    def _reset_demo_data(self):
        for attachment in Attachment.objects.filter(is_demo=True).exclude(file=''):
            storage, name = attachment.file.storage, attachment.file.name
            transaction.on_commit(lambda storage=storage, name=name: storage.delete(name))
        Attachment.objects.filter(is_demo=True).delete()
        Comment.objects.filter(is_demo=True).delete()
        Activity.objects.filter(is_demo=True).delete()
        Task.objects.filter(is_demo=True).delete()
        Project.objects.filter(is_demo=True).delete()
        User.objects.filter(is_demo=True).delete()

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo data seeding is disabled when DJANGO_DEBUG is false.')
        rng = random.Random(42)
        demo_organization, _ = Organization.objects.get_or_create(name='WorkDesk Demo')

        if options['reset']:
            self.stdout.write('Resetting explicitly marked demo data only...')
            self._reset_demo_data()
        elif Project.objects.filter(is_demo=True).exists():
            self.stdout.write(self.style.SUCCESS(
                'Demo data already exists; leaving all records unchanged. Use --reset to rebuild marked demo data.'
            ))
            return

        # --- Users ---
        users = {}
        for username, first, last, role, title, color in PEOPLE:
            user = User.objects.filter(username=username).first()
            if user and not user.is_demo:
                raise CommandError(
                    f'Cannot seed demo account {username!r}: that username belongs to a non-demo user.'
                )
            if not user:
                user = User(username=username, is_demo=True)
            user.organization = demo_organization
            user.is_demo = True
            user.first_name = first
            user.last_name = last
            user.email = f"{username}@example.com"
            user.role = role
            user.job_title = title
            user.color = color
            user.phone = PLACEHOLDER_PHONE
            user.bio = f"{title} on the WorkDesk demo team."
            user.is_staff = role == Role.ADMIN
            user.is_superuser = role == Role.ADMIN
            user.set_password(DEMO_PASSWORD)
            user.save()
            users[username] = user
        self.stdout.write(self.style.SUCCESS(f"[OK] {len(users)} users"))

        managers = [u for u in users.values() if u.role in (Role.ADMIN, Role.MANAGER)]
        members = [u for u in users.values() if u.role == Role.MEMBER]
        all_assignees = members + managers

        now = timezone.now()

        # --- Projects ---
        projects = []
        for i, (name, key, desc, color, icon) in enumerate(PROJECTS):
            existing_project = Project.objects.filter(
                organization=demo_organization, key=key,
            ).first()
            if existing_project and not existing_project.is_demo:
                raise CommandError(
                    f'Cannot seed demo project {key!r}: that key belongs to a non-demo project.'
                )
            owner = rng.choice(managers)
            project = Project.objects.create(
                name=name, key=key, description=desc, color=color, icon=icon,
                owner=owner, organization=demo_organization,
                is_demo=True,
                status=Project.Status.ACTIVE if i < 4 else Project.Status.ON_HOLD,
                due_date=(now + timedelta(days=rng.randint(10, 45))).date(),
                created_at=now - timedelta(days=rng.randint(25, 40)),
            )
            team = rng.sample(members, k=rng.randint(3, len(members))) + [owner]
            project.members.set(set(team))
            projects.append(project)
        self.stdout.write(self.style.SUCCESS(f"[OK] {len(projects)} projects"))

        # --- Tasks ---
        statuses = [Task.Status.TODO, Task.Status.IN_PROGRESS, Task.Status.REVIEW, Task.Status.DONE]
        status_weights = [30, 22, 13, 35]
        priorities = [Task.Priority.LOW, Task.Priority.MEDIUM, Task.Priority.HIGH, Task.Priority.URGENT]
        priority_weights = [22, 40, 26, 12]

        task_count = 0
        created_tasks = []
        for project in projects:
            n = rng.randint(12, 18)
            for _ in range(n):
                category = rng.choice(list(TASK_BANK.keys()))
                title = rng.choice(TASK_BANK[category])
                status = rng.choices(statuses, weights=status_weights)[0]
                priority = rng.choices(priorities, weights=priority_weights)[0]
                assignee = rng.choice(all_assignees) if rng.random() > 0.08 else None
                reporter = rng.choice(managers)

                created_at = now - timedelta(days=rng.randint(0, 13),
                                             hours=rng.randint(0, 23))
                completed_at = None
                if status == Task.Status.DONE:
                    # completed some time after creation, within the window
                    completed_at = created_at + timedelta(days=rng.randint(0, 4),
                                                           hours=rng.randint(1, 20))
                    if completed_at > now:
                        completed_at = now - timedelta(hours=rng.randint(1, 40))

                # due date: some overdue, some upcoming
                due_offset = rng.randint(-6, 20)
                due_date = (now + timedelta(days=due_offset)).date()

                task = Task(
                    title=title,
                    description=f"{title} for the {project.name} project. "
                                f"This covers the {category.lower()} work and acceptance criteria.",
                    project=project, status=status, priority=priority, category=category,
                    assignee=assignee, reporter=reporter, due_date=due_date,
                    estimate_hours=rng.choice([1, 2, 3, 5, 8]),
                    order=task_count,
                    created_at=created_at,
                    completed_at=completed_at,
                    is_demo=True,
                )
                task.save()
                created_tasks.append(task)
                task_count += 1

                # Comments on some tasks
                for _ in range(rng.choice([0, 0, 1, 2, 3])):
                    Comment.objects.create(
                        task=task,
                        author=rng.choice(all_assignees),
                        body=rng.choice(COMMENTS),
                        is_demo=True,
                        created_at=created_at + timedelta(hours=rng.randint(1, 30)),
                    )
        self.stdout.write(self.style.SUCCESS(f"[OK] {task_count} tasks (+ comments)"))

        # --- Attachments (text notes from members submitting work) ---
        notes = [
            "Uploaded the first draft — please review when you get a chance.",
            "Finished the implementation. Left a few TODOs in the code comments.",
            "Blocked: waiting on the design assets before I can continue.",
            "Attached the test results. All passing locally. ✅",
            "Progress update: about 70% done, on track for the deadline.",
            "Shared the spec doc and my notes here for reference.",
        ]
        att_count = 0
        for task in created_tasks:
            if task.assignee and task.status != Task.Status.TODO and rng.random() < 0.35:
                Attachment.objects.create(
                    task=task,
                    uploaded_by=task.assignee,
                    is_demo=True,
                    note=rng.choice(notes),
                    created_at=task.created_at + timedelta(hours=rng.randint(2, 40)),
                )
                att_count += 1
        self.stdout.write(self.style.SUCCESS(f"[OK] {att_count} attachments/notes"))

        # --- Activities (recent feed) ---
        for _ in range(40):
            task = rng.choice(created_tasks)
            verb, icon = rng.choice(VERBS)
            Activity.objects.create(
                actor=task.assignee or rng.choice(all_assignees),
                is_demo=True,
                verb=f"{verb} “{task.title}”",
                icon=icon,
                project=task.project,
                task=task,
                created_at=now - timedelta(days=rng.randint(0, 6), hours=rng.randint(0, 23)),
            )
        self.stdout.write(self.style.SUCCESS("[OK] activity feed"))

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Demo data ready! Log in with:"))
        self.stdout.write(f"   admin   / {DEMO_PASSWORD}   (Administrator)")
        self.stdout.write(f"   manager / {DEMO_PASSWORD}   (Project Manager)")
        self.stdout.write(f"   member  / {DEMO_PASSWORD}   (Team Member)")

