from django import forms

from accounts.models import User

from .models import Attachment, Comment, Project, Task


class ProjectForm(forms.ModelForm):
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


class TaskForm(forms.ModelForm):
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
        self.fields['assignee'].queryset = User.objects.order_by('first_name', 'username')
        self.fields['assignee'].required = False
        if user is not None and not (user.is_admin() or user.is_manager()):
            # Members can only file tasks into projects they belong to.
            self.fields['project'].queryset = user.projects.all() | user.owned_projects.all()


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ('body',)
        widgets = {
            'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 2,
                                          'placeholder': 'Write a comment…'}),
        }


class AttachmentForm(forms.ModelForm):
    class Meta:
        model = Attachment
        fields = ('file', 'note')
        widgets = {
            'file': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'note': forms.Textarea(attrs={'class': 'form-control', 'rows': 2,
                                          'placeholder': 'Add a note or describe your update / work…'}),
        }

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('file') and not cleaned.get('note', '').strip():
            raise forms.ValidationError('Attach a file or write a note (or both).')
        return cleaned
