from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.utils import timezone
from django.utils.text import slugify
from zoneinfo import available_timezones

from .models import Organization, PendingWorkspaceSignup, PrivacyRequest, Role, User


BASE_INPUT = 'form-control form-control-lg'
LEGAL_POLICY_VERSION = '2026-11-02'


def organization_seat_limit_message(organization):
    limit = organization.seat_limit
    return (
        f'This workspace has reached its {organization.get_plan_display()} limit '
        f'of {limit} accounts. Remove an existing account before adding another.'
    )


SUPABASE_EMAIL_HELP = (
    'This email is linked to your sign-in account and cannot be changed here.'
)


def _validate_unique_email(email, instance):
    if email and User.objects.filter(email__iexact=email).exclude(pk=instance.pk).exists():
        raise ValidationError('Another account already uses this email.')
    return email


def _lock_linked_email(form):
    """Supabase sign-in matches on email, so it must not drift from Supabase."""
    if form.instance.pk and form.instance.supabase_auth_id:
        form.fields['email'].disabled = True
        form.fields['email'].help_text = SUPABASE_EMAIL_HELP


class WorkspaceDetailsForm(forms.Form):
    organization_name = forms.CharField(max_length=120, label='Workspace name')
    organization_slug = forms.CharField(
        max_length=60,
        required=False,
        label='Workspace URL',
        validators=[RegexValidator(
            regex=r'^[a-z0-9]+(?:-[a-z0-9]+)*$',
            message='Use lowercase letters, numbers, and single hyphens only.',
        )],
    )
    organization_type = forms.ChoiceField(
        choices=[('', 'Select an organization type'), *Organization.OrganizationType.choices],
        label='Organization type',
    )
    team_size = forms.ChoiceField(
        choices=[('', 'Select a team size'), *Organization.TeamSize.choices],
        label='Team size',
    )
    industry = forms.ChoiceField(
        choices=[('', 'Select an industry'), *Organization.Industry.choices],
        required=False,
    )
    timezone = forms.ChoiceField(
        choices=[(zone, zone) for zone in sorted(available_timezones())],
        label='Timezone',
    )

    def __init__(self, *args, **kwargs):
        self.reserved_slug = kwargs.pop('reserved_slug', None)
        super().__init__(*args, **kwargs)
        self.fields['timezone'].initial = settings.TIME_ZONE
        for name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-select' if isinstance(
                field.widget, forms.Select,
            ) else BASE_INPUT
            field.widget.attrs.setdefault(
                'placeholder', field.label or name.replace('_', ' ').title(),
            )

    def clean_organization_name(self):
        name = self.cleaned_data['organization_name'].strip()
        if not name:
            raise forms.ValidationError('Enter a workspace name.')
        return name

    def clean_organization_slug(self):
        slug = self.cleaned_data.get('organization_slug', '').strip().lower()
        if not slug:
            slug = slugify(self.cleaned_data.get('organization_name', ''))
        if not slug or len(slug) > 60:
            raise forms.ValidationError('Enter a valid workspace URL.')
        reservations = PendingWorkspaceSignup.objects.filter(
            organization_slug=slug, expires_at__gt=timezone.now(),
        )
        if self.reserved_slug:
            reservations = reservations.exclude(organization_slug=self.reserved_slug)
        if Organization.objects.filter(slug=slug).exists() or reservations.exists():
            raise forms.ValidationError('That workspace URL is already in use.')
        return slug


class WorkspaceAdminForm(forms.Form):
    first_name = forms.CharField(max_length=30, required=True)
    last_name = forms.CharField(max_length=30, required=True)
    email = forms.EmailField(required=True)
    username = forms.CharField(
        max_length=150,
        required=False,
        validators=User._meta.get_field('username').validators,
    )
    job_title = forms.CharField(max_length=80, required=False)
    password1 = forms.CharField(
        label='Password',
        strip=False,
        max_length=128,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )
    password2 = forms.CharField(
        label='Confirm password',
        strip=False,
        max_length=128,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )
    accept_legal = forms.BooleanField(
        required=True,
        label='I agree to the Terms of Service and confirm I have read the Privacy Policy.',
        error_messages={
            'required': 'You must accept the Terms and acknowledge the Privacy Policy to create a workspace.',
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.update({
                'class': 'form-check-input' if name == 'accept_legal' else BASE_INPUT,
            })
            if name != 'accept_legal':
                field.widget.attrs.setdefault(
                    'placeholder', field.label or name.replace('_', ' ').title(),
                )

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                'An account with this email already exists. Sign in instead.',
            )
        return email

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if username and User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('That username is already in use.')
        return username

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'The passwords do not match.')
        if password1:
            user = User(
                username=cleaned_data.get('username') or cleaned_data.get('email', ''),
                first_name=cleaned_data.get('first_name', ''),
                last_name=cleaned_data.get('last_name', ''),
                email=cleaned_data.get('email', ''),
            )
            try:
                validate_password(password1, user=user)
            except ValidationError as error:
                self.add_error('password1', error)
        return cleaned_data


class UserCreateForm(forms.ModelForm):
    """Create accounts for admins or member accounts for managers.

    No password is set here: the new person receives a Supabase email link and
    chooses their own password.
    """
    first_name = forms.CharField(max_length=30, required=True)
    last_name = forms.CharField(max_length=30, required=True)
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=Role.choices, initial=Role.MEMBER)
    job_title = forms.CharField(max_length=80, required=False)

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'role', 'job_title')

    def __init__(self, *args, manager_mode=False, organization=None, **kwargs):
        self.manager_mode = manager_mode
        self.organization = organization
        super().__init__(*args, **kwargs)
        if self.manager_mode:
            self.fields.pop('role')
        for name, field in self.fields.items():
            css = 'form-select' if name == 'role' else 'form-control'
            field.widget.attrs.update({'class': css})

    def clean(self):
        cleaned_data = super().clean()
        if self.organization is not None and not self.organization.can_add_user:
            self.add_error(None, organization_seat_limit_message(self.organization))
        return cleaned_data

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('An account with this username already exists.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def save(self, commit=True, *, organization=None):
        user = super().save(commit=False)
        if organization is not None:
            user.organization = organization
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.role = Role.MEMBER if self.manager_mode else self.cleaned_data['role']
        user.job_title = self.cleaned_data.get('job_title', '')
        user.is_staff = False
        user.is_superuser = False
        user.set_unusable_password()
        if commit:
            user.save()
        return user


class AdminUserEditForm(forms.ModelForm):
    """Admin-facing form to edit an existing user's details and role."""
    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email', 'role', 'job_title',
                  'phone', 'is_active')
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'role': forms.Select(attrs={'class': 'form-select'}),
            'job_title': forms.TextInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _lock_linked_email(self)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user

    def clean_email(self):
        return _validate_unique_email(self.cleaned_data['email'], self.instance)


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update(
            {'class': BASE_INPUT, 'placeholder': 'Username'})
        self.fields['password'].widget.attrs.update(
            {'class': BASE_INPUT, 'placeholder': 'Password', 'autocomplete': 'current-password'})

    def clean_username(self):
        """Accept either the account username or its email address."""
        identifier = self.cleaned_data.get('username', '').strip()
        if '@' in identifier:
            user = User.objects.filter(email__iexact=identifier).only('username').first()
            if user:
                return user.username
        return identifier

    def clean(self):
        cleaned_data = super().clean()
        user = self.get_user()
        if user and user.is_demo and not settings.DEBUG:
            self.user_cache = None
            self.add_error(None, 'Invalid username or password.')
        return cleaned_data


class ProfileForm(forms.ModelForm):
    bio = forms.CharField(required=False, max_length=4000, widget=forms.Textarea(
        attrs={'class': 'form-control', 'rows': 3}
    ))

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email', 'job_title', 'phone', 'bio', 'avatar', 'color')
        widgets = {
            'first_name': forms.TextInput(attrs={'class': BASE_INPUT}),
            'last_name': forms.TextInput(attrs={'class': BASE_INPUT}),
            'email': forms.EmailInput(attrs={'class': BASE_INPUT}),
            'job_title': forms.TextInput(attrs={'class': BASE_INPUT}),
            'phone': forms.TextInput(attrs={'class': BASE_INPUT}),
            'bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'color': forms.TextInput(attrs={'type': 'color', 'class': 'form-control form-control-color'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _lock_linked_email(self)
        from tasks.forms import upload_help
        upload_help(self.fields['avatar'])

    def clean_email(self):
        return _validate_unique_email(self.cleaned_data['email'], self.instance)

    def clean_avatar(self):
        avatar = self.cleaned_data.get('avatar')
        # Only newly uploaded files have content_type; an unchanged avatar is
        # the stored file and needs no checks.
        if avatar and hasattr(avatar, 'content_type'):
            if not settings.UPLOADS_ENABLED:
                raise ValidationError('Avatar uploads are not available because file storage is not configured.')
            if avatar.size > settings.MAX_ATTACHMENT_SIZE:
                raise ValidationError(f'The maximum avatar size is {settings.MAX_UPLOAD_MB} MB.')
        return avatar

    def clean_color(self):
        color = self.cleaned_data.get('color', '')
        if color:
            RegexValidator(regex=r'^#[0-9A-Fa-f]{6}$', message='Enter a valid six-digit hex color.')(color)
        return color


class PrivacyRequestForm(forms.ModelForm):
    consent = forms.BooleanField(
        required=True,
        label='I agree that WorkDesk may use the details I submit to review and respond to this privacy request.',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    class Meta:
        model = PrivacyRequest
        fields = ('name', 'email', 'kind', 'details')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email'}),
            'kind': forms.Select(attrs={'class': 'form-select'}),
            'details': forms.Textarea(attrs={'class': 'form-control', 'rows': 5, 'maxlength': 4000}),
        }

    def clean_details(self):
        details = self.cleaned_data['details'].strip()
        if len(details) < 10:
            raise forms.ValidationError('Please include enough detail for us to understand your request.')
        return details


class PolicyAcceptanceForm(forms.Form):
    accept_legal = forms.BooleanField(
        required=True,
        label='I agree to the Terms of Service and confirm I have read the Privacy Policy.',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )


class ContactForm(forms.Form):
    name = forms.CharField(max_length=100, widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'name'}))
    email = forms.EmailField(max_length=254, widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email'}))
    subject = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    message = forms.CharField(min_length=10, max_length=5000, widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 6}))
    website = forms.CharField(required=False, widget=forms.HiddenInput())

    def clean_website(self):
        return self.cleaned_data.get('website', '').strip()


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(attrs={
            'class': BASE_INPUT, 'autocomplete': 'email', 'placeholder': 'you@company.com',
        }),
    )


class SupabaseSetPasswordForm(forms.Form):
    access_token = forms.CharField(widget=forms.HiddenInput(), max_length=8192)
    password1 = forms.CharField(
        label='New password', strip=False, max_length=128,
        widget=forms.PasswordInput(attrs={'class': BASE_INPUT, 'autocomplete': 'new-password'}),
    )
    password2 = forms.CharField(
        label='Confirm new password', strip=False, max_length=128,
        widget=forms.PasswordInput(attrs={'class': BASE_INPUT, 'autocomplete': 'new-password'}),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'The passwords do not match.')
        if password1:
            try:
                validate_password(password1, user=self.user)
            except ValidationError as error:
                self.add_error('password1', error)
        return cleaned_data
