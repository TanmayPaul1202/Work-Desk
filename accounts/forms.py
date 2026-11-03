from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.validators import RegexValidator
from django.utils import timezone

from .models import PrivacyRequest, Role, User


BASE_INPUT = 'form-control form-control-lg'
LEGAL_POLICY_VERSION = '2026-11-02'


class SignUpForm(UserCreationForm):
    first_name = forms.CharField(max_length=30, required=True, label='First name')
    last_name = forms.CharField(max_length=30, required=True, label='Last name')
    email = forms.EmailField(required=True, label='Email address')
    job_title = forms.CharField(max_length=80, required=False, label='Job title')
    accept_legal = forms.BooleanField(
        required=True,
        label='I agree to the Terms of Service and confirm I have read the Privacy Policy.',
        error_messages={'required': 'You must accept the Terms and acknowledge the Privacy Policy to create an account.'},
    )

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email',
                  'job_title', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.update({'class': BASE_INPUT})
            field.widget.attrs.setdefault('placeholder', field.label or name.replace('_', ' ').title())
        self.fields['accept_legal'].widget.attrs.update({'class': 'form-check-input'})
        self.fields['password1'].widget.attrs['autocomplete'] = 'new-password'
        self.fields['password2'].widget.attrs['autocomplete'] = 'new-password'

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        # Public signup always creates a least-privileged account. Never trust
        # a role supplied in POST data.
        user.role = Role.MEMBER
        user.job_title = self.cleaned_data.get('job_title', '')
        user.legal_acceptance_at = timezone.now()
        user.legal_acceptance_version = LEGAL_POLICY_VERSION
        if commit:
            user.save()
        return user


class AdminUserCreateForm(UserCreationForm):
    """Admin-facing form to create a new team member."""
    first_name = forms.CharField(max_length=30, required=True)
    last_name = forms.CharField(max_length=30, required=True)
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=Role.choices, initial=Role.MEMBER)
    job_title = forms.CharField(max_length=80, required=False)

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'role',
                  'job_title', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            css = 'form-select' if name == 'role' else 'form-control'
            field.widget.attrs.update({'class': css})

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.role = self.cleaned_data['role']
        user.job_title = self.cleaned_data.get('job_title', '')
        user.is_staff = user.role == Role.ADMIN
        user.is_superuser = user.role == Role.ADMIN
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

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = user.role == Role.ADMIN
        user.is_superuser = user.role == Role.ADMIN
        if commit:
            user.save()
        return user

    def clean_email(self):
        email = self.cleaned_data['email']
        qs = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if email and qs.exists():
            raise forms.ValidationError('Another account already uses this email.')
        return email


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['role'] = forms.ChoiceField(
            label='Sign in as',
            choices=(('', 'Choose your role'), *Role.choices),
            required=True,
            widget=forms.Select(attrs={'class': 'form-select form-select-lg'}),
        )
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
        selected_role = cleaned_data.get('role')
        if user and user.is_demo and not settings.DEBUG:
            self.user_cache = None
            self.add_error(None, 'Invalid username or password.')
            return cleaned_data
        if user and selected_role and user.role != selected_role:
            self.add_error(None, 'The selected role does not match this account. Check your details and try again.')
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
