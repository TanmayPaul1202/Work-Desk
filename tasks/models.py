from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Project(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        ON_HOLD = 'ON_HOLD', 'On Hold'
        COMPLETED = 'COMPLETED', 'Completed'

    name = models.CharField(max_length=120)
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='projects',
    )
    key = models.CharField(max_length=10, help_text='Short code, e.g. WEB')
    description = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    color = models.CharField(max_length=7, default='#6d28d9')
    icon = models.CharField(max_length=40, default='fa-diagram-project')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name='owned_projects')
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='projects', blank=True)
    is_demo = models.BooleanField(default=False, editable=False)
    due_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['organization', 'key'], name='unique_project_org_key',
            ),
        ]

    def __str__(self):
        return f'{self.key} · {self.name}'

    def get_absolute_url(self):
        return reverse('tasks:board', args=[self.pk])

    @property
    def task_count(self):
        return self.total if hasattr(self, 'total') else self.tasks.count()

    @property
    def done_count(self):
        return self.completed if hasattr(self, 'completed') else self.tasks.filter(
            status=Task.Status.DONE
        ).count()

    @property
    def progress(self):
        total = self.task_count
        if not total:
            return 0
        return round(self.done_count / total * 100)


class Task(models.Model):
    class Status(models.TextChoices):
        TODO = 'TODO', 'To Do'
        IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
        REVIEW = 'REVIEW', 'Review'
        DONE = 'DONE', 'Done'

    class Priority(models.TextChoices):
        LOW = 'LOW', 'Low'
        MEDIUM = 'MEDIUM', 'Medium'
        HIGH = 'HIGH', 'High'
        URGENT = 'URGENT', 'Urgent'

    CATEGORY_CHOICES = [
        ('Frontend', 'Frontend'),
        ('Backend', 'Backend'),
        ('Database', 'Database'),
        ('Design', 'Design'),
        ('Testing', 'Testing'),
        ('DevOps', 'DevOps'),
        ('Docs', 'Docs'),
        ('General', 'General'),
    ]

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='tasks')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(max_length=6, choices=Priority.choices, default=Priority.MEDIUM)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='General')
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='assigned_tasks')
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name='reported_tasks')
    due_date = models.DateField(null=True, blank=True)
    estimate_hours = models.PositiveIntegerField(default=0)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    is_demo = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ['order', '-created_at']
        indexes = [
            models.Index(fields=['project', 'status', 'order'], name='task_board_order_idx'),
            models.Index(fields=['assignee', 'status', 'due_date'], name='task_assignee_due_idx'),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('tasks:detail', args=[self.pk])

    def save(self, *args, **kwargs):
        if self.status == self.Status.DONE and self.completed_at is None:
            self.completed_at = timezone.now()
        if self.status != self.Status.DONE:
            self.completed_at = None
        super().save(*args, **kwargs)

    @property
    def is_overdue(self):
        return (self.due_date and self.status != self.Status.DONE
                and self.due_date < timezone.now().date())

    @property
    def priority_rank(self):
        return {'LOW': 1, 'MEDIUM': 2, 'HIGH': 3, 'URGENT': 4}.get(self.priority, 2)

    PRIORITY_META = {
        'LOW': {'color': '#15803d', 'icon': 'fa-arrow-down'},
        'MEDIUM': {'color': '#0369a1', 'icon': 'fa-equals'},
        'HIGH': {'color': '#a16207', 'icon': 'fa-arrow-up'},
        'URGENT': {'color': '#be123c', 'icon': 'fa-fire'},
    }

    CATEGORY_META = {
        'Frontend': {'color': '#6d28d9', 'icon': 'fa-palette'},
        'Backend': {'color': '#0369a1', 'icon': 'fa-server'},
        'Database': {'color': '#0f766e', 'icon': 'fa-database'},
        'Design': {'color': '#be185d', 'icon': 'fa-pen-nib'},
        'Testing': {'color': '#a16207', 'icon': 'fa-vial'},
        'DevOps': {'color': '#475569', 'icon': 'fa-gears'},
        'Docs': {'color': '#0e7490', 'icon': 'fa-book'},
        'General': {'color': '#475569', 'icon': 'fa-thumbtack'},
    }

    STATUS_META = {
        'TODO': {'color': '#475569', 'icon': 'fa-list-check'},
        'IN_PROGRESS': {'color': '#1d4ed8', 'icon': 'fa-spinner'},
        'REVIEW': {'color': '#92400e', 'icon': 'fa-magnifying-glass'},
        'DONE': {'color': '#15803d', 'icon': 'fa-circle-check'},
    }

    @property
    def priority_meta(self):
        return self.PRIORITY_META.get(self.priority, self.PRIORITY_META['MEDIUM'])

    @property
    def category_meta(self):
        return self.CATEGORY_META.get(self.category, self.CATEGORY_META['General'])

    @property
    def status_meta(self):
        return self.STATUS_META.get(self.status, self.STATUS_META['TODO'])


class Attachment(models.Model):
    """A file and/or text note attached to a task by any team member.

    Members (employees) use this to submit work, notes or evidence on the
    tasks assigned to them, even though they cannot create tasks themselves.
    """
    task = models.ForeignKey('Task', on_delete=models.CASCADE, related_name='attachments')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    is_demo = models.BooleanField(default=False, editable=False)
    file = models.FileField(upload_to='attachments/%Y/%m/', blank=True, null=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Attachment on {self.task} by {self.uploaded_by}'

    @property
    def filename(self):
        return self.file.name.rsplit('/', 1)[-1] if self.file else ''

    @property
    def is_image(self):
        name = (self.file.name or '').lower() if self.file else ''
        return name.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg'))

    @property
    def icon(self):
        name = (self.file.name or '').lower() if self.file else ''
        if self.is_image:
            return 'fa-file-image'
        if name.endswith('.pdf'):
            return 'fa-file-pdf'
        if name.endswith(('.zip', '.rar', '.7z')):
            return 'fa-file-zipper'
        if name.endswith(('.doc', '.docx')):
            return 'fa-file-word'
        if name.endswith(('.xls', '.xlsx', '.csv')):
            return 'fa-file-excel'
        if name.endswith(('.py', '.js', '.html', '.css', '.json')):
            return 'fa-file-code'
        return 'fa-file-lines' if self.file else 'fa-note-sticky'


class Comment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    is_demo = models.BooleanField(default=False, editable=False)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Comment by {self.author} on {self.task}'


class Activity(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    is_demo = models.BooleanField(default=False, editable=False)
    verb = models.CharField(max_length=200)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True,
                                related_name='activities')
    task = models.ForeignKey(Task, on_delete=models.CASCADE, null=True, blank=True,
                             related_name='activities')
    icon = models.CharField(max_length=40, default='fa-bolt')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Activities'

    def __str__(self):
        return f'{self.actor} {self.verb}'


def log_activity(actor, verb, icon='fa-bolt', project=None, task=None):
    Activity.objects.create(actor=actor, verb=verb, icon=icon, project=project, task=task)
