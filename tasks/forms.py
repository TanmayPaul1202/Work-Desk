import os
import re

from django import forms
from django.conf import settings

from accounts.models import User

from .models import Attachment, Comment, Project, Task


UPLOADS_DISABLED_MESSAGE = (
    'File uploads are not available because file storage is not configured. '
    'You can still add a note.'
)


def upload_help(field):
    """Explain the size limit, or disable the input when uploads are off."""
    if settings.UPLOADS_ENABLED:
        field.help_text = f'Up to {settings.MAX_UPLOAD_MB} MB.'
    else:
        field.disabled = True
        field.help_text = UPLOADS_DISABLED_MESSAGE


class ProjectForm(forms.ModelForm):
    description = forms.CharField(required=False, max_length=10000, widget=forms.Textarea(
        attrs={'class': 'form-control', 'rows': 3}
    ))

    class Meta:
        model = Project
        fields = ('name', 'key', 'description', 'status', 'color', 'icon', 'members', 'due_date')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'key': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. WEB'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color'}),
            'icon': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'fa-diagram-project'}),
            'members': forms.SelectMultiple(attrs={'class': 'form-select', 'size': 6}),
            'due_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user is not None:
            self.fields['members'].queryset = User.objects.filter(
                organization_id=user.organization_id,
            ).order_by('first_name', 'username')
        else:
            self.fields['members'].queryset = User.objects.none()

    def clean_key(self):
        key = self.cleaned_data['key'].strip().upper()
        if self.user is not None:
            projects = Project.objects.filter(
                organization_id=self.user.organization_id, key=key,
            )
            if self.instance.pk:
                projects = projects.exclude(pk=self.instance.pk)
            if projects.exists():
                raise forms.ValidationError('This project key is already in use in your workspace.')
        return key

    def clean_color(self):
        color = self.cleaned_data['color']
        if not re.fullmatch(r'#[0-9A-Fa-f]{6}', color):
            raise forms.ValidationError('Enter a valid six-digit hex color.')
        return color

    def clean_icon(self):
        icon = self.cleaned_data['icon'].strip()
        if not re.fullmatch(r'fa-[a-z0-9-]{1,36}', icon):
            raise forms.ValidationError('Enter a valid Font Awesome icon class.')
        return icon


class TaskForm(forms.ModelForm):
    description = forms.CharField(required=False, max_length=10000, widget=forms.Textarea(
        attrs={'class': 'form-control', 'rows': 4}
    ))

    class Meta:
        model = Task
        fields = ('title', 'description', 'project', 'status', 'priority', 'category',
                  'assignee', 'due_date', 'estimate_hours')
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control form-control-lg',
                                            'placeholder': 'What needs to be done?'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'project': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'priority': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'assignee': forms.Select(attrs={'class': 'form-select'}),
            'due_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'estimate_hours': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assignee'].queryset = User.objects.filter(
            organization_id=user.organization_id if user is not None else None,
        ).order_by('first_name', 'username')
        self.fields['assignee'].required = False
        if user is not None:
            # Validate project IDs against the user's actual project scope.
            from django.db.models import Q
            projects = Project.objects.filter(organization_id=user.organization_id)
            if not user.is_admin():
                projects = projects.filter(Q(owner=user) | Q(members=user))
            self.fields['project'].queryset = projects.distinct()
        else:
            self.fields['project'].queryset = Project.objects.none()


class CommentForm(forms.ModelForm):
    body = forms.CharField(max_length=5000, widget=forms.Textarea(
        attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Write a comment…'}
    ))

    class Meta:
        model = Comment
        fields = ('body',)
        widgets = {
            'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 2,
                                          'placeholder': 'Write a comment…'}),
        }


class AttachmentForm(forms.ModelForm):
    ALLOWED_EXTENSIONS = {
        '.pdf', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.txt', '.csv',
        '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.zip',
    }

    class Meta:
        model = Attachment
        fields = ('file', 'note')
        widgets = {
            'file': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'note': forms.Textarea(attrs={'class': 'form-control', 'rows': 2,
                                          'placeholder': 'Add a note or describe your update / work…'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        upload_help(self.fields['file'])

    def clean(self):
        cleaned = super().clean()
        uploaded = cleaned.get('file')
        if not uploaded and not cleaned.get('note', '').strip():
            raise forms.ValidationError('Attach a file or write a note (or both).')
        if uploaded:
            if not settings.UPLOADS_ENABLED:
                self.add_error('file', UPLOADS_DISABLED_MESSAGE)
                return cleaned
            if uploaded.size > settings.MAX_ATTACHMENT_SIZE:
                self.add_error('file', f'The maximum attachment size is {settings.MAX_UPLOAD_MB} MB.')
            ext = os.path.splitext(uploaded.name)[1].lower()
            if ext not in self.ALLOWED_EXTENSIONS:
                self.add_error('file', 'This file type is not allowed.')
            elif not self._content_matches_extension(uploaded, ext):
                self.add_error('file', 'The file contents do not match the selected file type.')
        return cleaned

    @staticmethod
    def _content_matches_extension(uploaded, ext):
        """Check file signatures for binary formats and reject binary text."""
        try:
            head = uploaded.read(16)
            uploaded.seek(0)
        except (AttributeError, OSError):
            return False

        signatures = {
            '.pdf': lambda data: data.startswith(b'%PDF-'),
            '.png': lambda data: data.startswith(b'\x89PNG\r\n\x1a\n'),
            '.jpg': lambda data: data.startswith(b'\xff\xd8\xff'),
            '.jpeg': lambda data: data.startswith(b'\xff\xd8\xff'),
            '.gif': lambda data: data.startswith((b'GIF87a', b'GIF89a')),
            '.webp': lambda data: data.startswith(b'RIFF') and data[8:12] == b'WEBP',
            '.zip': lambda data: data.startswith((b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08')),
            '.docx': lambda data: data.startswith(b'PK\x03\x04'),
            '.xlsx': lambda data: data.startswith(b'PK\x03\x04'),
            '.pptx': lambda data: data.startswith(b'PK\x03\x04'),
            '.doc': lambda data: data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'),
            '.xls': lambda data: data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'),
            '.ppt': lambda data: data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'),
        }
        if ext in signatures:
            return signatures[ext](head)
        if ext in {'.txt', '.csv'}:
            return b'\x00' not in head
        return False

    def save(self, commit=True):
        attachment = super().save(commit=False)
        if attachment.file:
            # Django's storage layer also normalizes names; strip path
            # components and unsafe characters before handing it the name.
            raw_name = os.path.basename(attachment.file.name.replace('\\', '/'))
            stem, ext = os.path.splitext(raw_name)
            stem = re.sub(r'[^A-Za-z0-9._-]+', '_', stem).strip('._-') or 'attachment'
            attachment.file.name = f'{stem[:100]}{ext.lower()}'
        if commit:
            attachment.save()
            self.save_m2m()
        return attachment
