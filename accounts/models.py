from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone as django_timezone
from django.utils.text import slugify
from html import escape
from urllib.parse import quote


class Role(models.TextChoices):
    ADMIN = 'ADMIN', 'Administrator'
    MANAGER = 'MANAGER', 'Project Manager'
    MEMBER = 'MEMBER', 'Team Member'


# Per-role theme configuration. Each role gets a distinct color scheme so the
# whole UI (sidebar, accents, gradients, badges) changes based on who logs in.
ROLE_THEMES = {
    Role.ADMIN: {
        'key': 'admin',
        'label': 'Administrator',
        'primary': '#be123c',      # accessible rose/crimson
        'primary_dark': '#881337',
        'accent': '#b45309',
        'gradient': 'linear-gradient(135deg, #be123c 0%, #b45309 100%)',
        'soft': '#fff1f2',
        'icon': 'fa-user-shield',
    },
    Role.MANAGER: {
        'key': 'manager',
        'label': 'Project Manager',
        'primary': '#6d28d9',      # violet/indigo
        'primary_dark': '#4c1d95',
        'accent': '#1d4ed8',
        'gradient': 'linear-gradient(135deg, #6d28d9 0%, #1d4ed8 100%)',
        'soft': '#f5f3ff',
        'icon': 'fa-user-tie',
    },
    Role.MEMBER: {
        'key': 'member',
        'label': 'Team Member',
        'primary': '#0f766e',      # accessible teal/green
        'primary_dark': '#115e59',
        'accent': '#15803d',
        'gradient': 'linear-gradient(135deg, #0f766e 0%, #15803d 100%)',
        'soft': '#f0fdfa',
        'icon': 'fa-user-astronaut',
    },
}

DEFAULT_THEME = {
    'key': 'public',
    'label': 'WorkDesk',
    'primary': '#4f46e5',
    'primary_dark': '#3730a3',
    'accent': '#7c3aed',
    'gradient': 'linear-gradient(135deg, #4f46e5 0%, #6d28d9 60%, #0369a1 100%)',
    'soft': '#eef2ff',
    'icon': 'fa-list-check',
}


class Organization(models.Model):
    """A team's private WorkDesk workspace."""

    class OrganizationType(models.TextChoices):
        COMPANY = 'COMPANY', 'Company'
        STARTUP = 'STARTUP', 'Startup'
        AGENCY = 'AGENCY', 'Agency'
        PERSONAL_TEAM = 'PERSONAL_TEAM', 'Personal Team'
        OTHER = 'OTHER', 'Other'

    class TeamSize(models.TextChoices):
        JUST_ME = 'JUST_ME', 'Just Me'
        SIZE_2_10 = '2_10', '2-10'
        SIZE_11_50 = '11_50', '11-50'
        SIZE_51_200 = '51_200', '51-200'
        SIZE_200_PLUS = '200_PLUS', '200+'

    class Industry(models.TextChoices):
        IT = 'IT', 'IT'
        EDUCATION = 'EDUCATION', 'Education'
        MARKETING = 'MARKETING', 'Marketing'
        FINANCE = 'FINANCE', 'Finance'
        HEALTHCARE = 'HEALTHCARE', 'Healthcare'
        MANUFACTURING = 'MANUFACTURING', 'Manufacturing'
        OTHER = 'OTHER', 'Other'

    class Plan(models.TextChoices):
        FREE_20 = 'FREE_20', 'Free (20 seats)'
        TEAM_50 = 'TEAM_50', '50 seats'
        TEAM_100 = 'TEAM_100', '100 seats'
        UNLIMITED = 'UNLIMITED', 'Unlimited seats'

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=60, unique=True)
    organization_type = models.CharField(
        max_length=16, choices=OrganizationType.choices,
        default=OrganizationType.OTHER,
    )
    team_size = models.CharField(
        max_length=10, choices=TeamSize.choices, default=TeamSize.JUST_ME,
    )
    industry = models.CharField(
        max_length=16, choices=Industry.choices, blank=True,
    )
    timezone = models.CharField(max_length=64, default='UTC')
    plan = models.CharField(
        max_length=12, choices=Plan.choices, default=Plan.FREE_20,
    )
    created_at = models.DateTimeField(default=django_timezone.now)

    class Meta:
        ordering = ['name', 'pk']

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:60].strip('-') or f'workspace-{self.pk or "new"}'
            candidate = base
            suffix = 2
            while Organization.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                tail = f'-{suffix}'
                candidate = f'{base[:60 - len(tail)].rstrip("-")}{tail}'
                suffix += 1
            self.slug = candidate
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    @property
    def seat_limit(self):
        return {
            self.Plan.FREE_20: 20,
            self.Plan.TEAM_50: 50,
            self.Plan.TEAM_100: 100,
            self.Plan.UNLIMITED: None,
        }[self.plan]

    @property
    def seats_used(self):
        return self.users.count()

    @property
    def seats_remaining(self):
        limit = self.seat_limit
        return None if limit is None else max(0, limit - self.seats_used)

    @property
    def can_add_user(self):
        remaining = self.seats_remaining
        return remaining is None or remaining > 0


class User(AbstractUser):
    """Custom user with a role field and profile info."""

    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name='users',
    )
    supabase_auth_id = models.UUIDField(null=True, blank=True, unique=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    job_title = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    bio = models.TextField(blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    color = models.CharField(max_length=7, blank=True, help_text='Personal accent color hex')
    is_demo = models.BooleanField(default=False, editable=False)
    legal_acceptance_at = models.DateTimeField(null=True, blank=True)
    legal_acceptance_version = models.CharField(max_length=20, blank=True)

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower('email'),
                condition=~models.Q(email=''),
                name='unique_user_email_ci',
                violation_error_message='Another account already uses this email.',
            ),
        ]

    @property
    def theme(self):
        return ROLE_THEMES.get(self.role, DEFAULT_THEME)

    @property
    def initials(self):
        first = (self.first_name or self.username or '?')[:1]
        last = (self.last_name or '')[:1]
        return (first + last).upper()

    @property
    def avatar_url(self):
        """Uploaded avatar or local initials SVG; no third-party avatar request."""
        if self.avatar:
            return self.avatar.url
        initials = escape(self.initials)
        background = self.theme['primary']
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
            f'<rect width="96" height="96" rx="48" fill="{background}"/>'
            '<text x="48" y="55" text-anchor="middle" '
            'font-family="Arial,sans-serif" font-size="34" font-weight="700" '
            'fill="#ffffff">'
            f'{initials}</text></svg>'
        )
        return 'data:image/svg+xml,' + quote(svg, safe='')

    @property
    def display_name(self):
        full = self.get_full_name()
        return full or self.username

    def is_admin(self):
        return self.role == Role.ADMIN

    def is_manager(self):
        return self.role == Role.MANAGER

    def is_member(self):
        return self.role == Role.MEMBER

    def __str__(self):
        return f'{self.display_name} ({self.get_role_display()})'


class PendingWorkspaceSignup(models.Model):
    """Short-lived workspace signup data, never including a password."""

    token_digest = models.CharField(max_length=64, unique=True)
    organization_name = models.CharField(max_length=120)
    organization_slug = models.SlugField(max_length=60, unique=True)
    organization_type = models.CharField(
        max_length=16, choices=Organization.OrganizationType.choices,
    )
    team_size = models.CharField(
        max_length=10, choices=Organization.TeamSize.choices,
    )
    industry = models.CharField(
        max_length=16, choices=Organization.Industry.choices, blank=True,
    )
    timezone = models.CharField(max_length=64)
    first_name = models.CharField(max_length=30)
    last_name = models.CharField(max_length=30)
    email = models.EmailField()
    username = models.CharField(max_length=150, blank=True)
    job_title = models.CharField(max_length=80, blank=True)
    legal_acceptance_version = models.CharField(max_length=20)
    created_at = models.DateTimeField(default=django_timezone.now)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['expires_at', 'consumed_at'])]


class RateLimitAttempt(models.Model):
    """Short lived request events keyed by a one-way IP digest."""
    scope = models.CharField(max_length=16)
    ip_digest = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(default=django_timezone.now, db_index=True)

    class Meta:
        indexes = [models.Index(fields=['scope', 'ip_digest', 'created_at'])]


class PrivacyRequest(models.Model):
    class Kind(models.TextChoices):
        ACCESS = 'ACCESS', 'Access my data'
        CORRECTION = 'CORRECTION', 'Correct my data'
        ERASURE = 'ERASURE', 'Delete my data'
        COMPLAINT = 'COMPLAINT', 'Privacy complaint'
        OTHER = 'OTHER', 'Other privacy request'

    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        REVIEW = 'REVIEW', 'In review'
        RESOLVED = 'RESOLVED', 'Resolved'

    user = models.ForeignKey(
        'accounts.User', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='privacy_requests',
    )
    name = models.CharField(max_length=120)
    email = models.EmailField()
    kind = models.CharField(max_length=12, choices=Kind.choices)
    details = models.TextField(max_length=4000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(default=django_timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_kind_display()} from {self.email}'
