from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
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


class User(AbstractUser):
    """Custom user with a role field and profile info."""

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    job_title = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    bio = models.TextField(blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    color = models.CharField(max_length=7, blank=True, help_text='Personal accent color hex')
    is_demo = models.BooleanField(default=False, editable=False)
    legal_acceptance_at = models.DateTimeField(null=True, blank=True)
    legal_acceptance_version = models.CharField(max_length=20, blank=True)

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


class ContactRateLimit(models.Model):
    """Short lived, privacy-minimized contact form abuse counter."""
    ip_digest = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        indexes = [models.Index(fields=['ip_digest', 'created_at'])]


class RateLimitAttempt(models.Model):
    """Short lived request events keyed by a one-way IP digest."""
    scope = models.CharField(max_length=16)
    ip_digest = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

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
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_kind_display()} from {self.email}'
