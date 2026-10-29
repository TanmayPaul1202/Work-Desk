from django.contrib.auth.models import AbstractUser
from django.db import models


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
        'primary': '#e11d48',      # rose/crimson
        'primary_dark': '#9f1239',
        'accent': '#f59e0b',
        'gradient': 'linear-gradient(135deg, #e11d48 0%, #f59e0b 100%)',
        'soft': '#fff1f2',
        'icon': 'fa-user-shield',
    },
    Role.MANAGER: {
        'key': 'manager',
        'label': 'Project Manager',
        'primary': '#6d28d9',      # violet/indigo
        'primary_dark': '#4c1d95',
        'accent': '#2563eb',
        'gradient': 'linear-gradient(135deg, #6d28d9 0%, #2563eb 100%)',
        'soft': '#f5f3ff',
        'icon': 'fa-user-tie',
    },
    Role.MEMBER: {
        'key': 'member',
        'label': 'Team Member',
        'primary': '#0d9488',      # teal/green
        'primary_dark': '#0f766e',
        'accent': '#22c55e',
        'gradient': 'linear-gradient(135deg, #0d9488 0%, #22c55e 100%)',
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
    'gradient': 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 60%, #0ea5e9 100%)',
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
        """Uploaded avatar if present, otherwise a colorful generated avatar.

        Uses DiceBear (privacy-safe, deterministic per username) so every
        member gets a distinct, non-photographic illustrated avatar.
        """
        if self.avatar:
            return self.avatar.url
        seed = self.username or self.display_name or 'user'
        return (
            'https://api.dicebear.com/9.x/thumbs/svg'
            f'?seed={seed}&radius=50&backgroundType=gradientLinear'
        )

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
