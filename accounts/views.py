from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView, redirect_to_login
from django.conf import settings
from django.core.paginator import Paginator
from django.core.mail import EmailMessage
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.html import strip_tags
from django.http import Http404, JsonResponse
from django.urls import reverse
from django.utils.text import slugify
from urllib.parse import urlencode
from datetime import timedelta
import hashlib
import logging
import secrets
import uuid
from django.views.decorators.http import require_GET, require_POST

from tasks.models import Task

from .forms import (AdminUserEditForm, ContactForm, ForgotPasswordForm, LoginForm,
                    LEGAL_POLICY_VERSION, PolicyAcceptanceForm,
                    PrivacyRequestForm, ProfileForm, SupabaseSetPasswordForm,
                    UserCreateForm,
                    organization_seat_limit_message,
                    WorkspaceAdminForm, WorkspaceDetailsForm)
from .models import (
    Organization, PendingWorkspaceSignup, PrivacyRequest, Role, User,
)
from . import invitations, ratelimit, supabase_auth

logger = logging.getLogger(__name__)


def _record_limited_request(request, scope, *, limit, window):
    """Record an IP-scoped request using only a keyed digest, never the IP."""
    return ratelimit.hit(request, scope, limit=limit, window=window)


def home(request):
    """Public landing page."""
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    return render(request, 'accounts/home.html')


def about(request):
    return render(request, 'accounts/about.html')


def contact(request):
    form = ContactForm(request.POST or None)
    if request.method == 'POST':
        if not ratelimit.hit(request, 'contact', limit=3, window=timedelta(hours=1)):
            form.add_error(None, 'Please wait before sending another message.')
            return render(request, 'accounts/contact.html', {'form': form}, status=429)
        if form.is_valid():
            if not form.cleaned_data['website']:
                if not settings.CONTACT_EMAIL:
                    form.add_error(None, 'Contact email is not configured. Please try again later.')
                    return render(request, 'accounts/contact.html', {'form': form}, status=503)
                try:
                    email = EmailMessage(
                        subject=f"WorkDesk contact: {form.cleaned_data['subject'][:150]}",
                        body=(f"From: {form.cleaned_data['name']} <{form.cleaned_data['email']}>\n\n"
                              f"{strip_tags(form.cleaned_data['message'])}"),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        to=[settings.CONTACT_EMAIL],
                        reply_to=[form.cleaned_data['email']],
                    )
                    if email.send(fail_silently=False) != 1:
                        raise RuntimeError('Configured email backend did not accept the message.')
                except Exception:
                    logger.exception('Unable to send a WorkDesk contact message')
                    form.add_error(None, 'We could not send your message right now. Please try again later.')
                    return render(request, 'accounts/contact.html', {'form': form}, status=503)
            messages.success(request, 'Your message has been sent. Thank you for contacting WorkDesk.')
            return redirect('accounts:contact')
        for bound_field in form:
            if bound_field.errors:
                bound_field.field.widget.attrs.update({
                    'aria-invalid': 'true',
                    'aria-describedby': f'{bound_field.id_for_label}-error',
                })
    return render(request, 'accounts/contact.html', {'form': form})


def privacy_policy(request):
    return render(request, 'legal/privacy.html')


def terms_of_service(request):
    return render(request, 'legal/terms.html')


def cookies_policy(request):
    return render(request, 'legal/cookies.html')


def refund_policy(request):
    return render(request, 'legal/refunds.html')


def privacy_request(request):
    initial = {}
    if request.user.is_authenticated:
        initial = {
            'name': request.user.get_full_name(),
            'email': request.user.email,
        }
    if request.method == 'POST':
        if not _record_limited_request(
            request, 'privacy', limit=5, window=timedelta(hours=1),
        ):
            messages.error(request, 'Too many requests were submitted. Please try again later.')
            form = PrivacyRequestForm(request.POST)
            return render(request, 'legal/privacy_request.html', {'form': form}, status=429)
        form = PrivacyRequestForm(request.POST)
        if form.is_valid():
            item = form.save(commit=False)
            item.user = request.user if request.user.is_authenticated else None
            item.save()
            if item.user is None:
                _notify_unlinked_privacy_request(item)
            messages.success(request, f'Your privacy request was recorded. Reference: {item.pk}.')
            return redirect('accounts:privacy_request')
    else:
        form = PrivacyRequestForm(initial=initial)
    return render(request, 'legal/privacy_request.html', {'form': form})


def _notify_unlinked_privacy_request(item):
    """Signed-out requests belong to no workspace, so no admin screen shows
    them; forward them to the operator contact address instead."""
    if not settings.CONTACT_EMAIL:
        logger.warning('Privacy request %s has no workspace and DJANGO_CONTACT_EMAIL is not set.', item.pk)
        return
    try:
        EmailMessage(
            subject=f'WorkDesk privacy request #{item.pk}: {item.get_kind_display()}',
            body=(f'Reference: {item.pk}\nFrom: {item.name} <{item.email}>\n'
                  f'Type: {item.get_kind_display()}\n\n{strip_tags(item.details)}'),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[settings.CONTACT_EMAIL],
            reply_to=[item.email],
        ).send(fail_silently=False)
    except Exception:
        logger.exception('Unable to forward privacy request %s', item.pk)


@login_required
def accept_policies(request):
    if (request.user.legal_acceptance_at
            and request.user.legal_acceptance_version == LEGAL_POLICY_VERSION):
        return redirect('dashboard:home')
    if request.method == 'POST':
        form = PolicyAcceptanceForm(request.POST)
        if form.is_valid():
            request.user.legal_acceptance_at = timezone.now()
            request.user.legal_acceptance_version = LEGAL_POLICY_VERSION
            request.user.save(update_fields=['legal_acceptance_at', 'legal_acceptance_version'])
            messages.success(request, 'Your policy acceptance has been recorded.')
            return redirect('dashboard:home')
    else:
        form = PolicyAcceptanceForm()
    return render(request, 'legal/accept_policies.html', {'form': form})


class AppLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True
    LOGIN_WINDOW = timedelta(minutes=15)
    LOGIN_LIMIT = 10

    def post(self, request, *args, **kwargs):
        if ratelimit.recent_count(request, 'login', self.LOGIN_WINDOW) >= self.LOGIN_LIMIT:
            self._rate_blocked = True
            messages.error(request, 'Too many sign-in attempts. Please wait 15 minutes and try again.')
            return self.form_invalid(self.get_form())
        identifier = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        supabase_user = User.objects.filter(
            supabase_auth_id__isnull=False,
        ).filter(
            Q(username__iexact=identifier) | Q(email__iexact=identifier),
        ).first() if identifier and password else None
        if not supabase_user:
            return super().post(request, *args, **kwargs)

        form = self.get_form()
        if form.is_valid():
            return self.form_valid(form)
        try:
            result = supabase_auth.sign_in_with_password(supabase_user.email, password)
        except supabase_auth.SupabaseAuthError as error:
            form.add_error(None, error.public_message)
            return self.form_invalid(form)
        provider_user = result.get('user') or {}
        if (str(provider_user.get('id')) != str(supabase_user.supabase_auth_id)
                or (provider_user.get('email') or '').casefold() != supabase_user.email.casefold()):
            form.add_error(None, 'We could not verify this account. Please try again.')
            return self.form_invalid(form)
        if not (provider_user.get('email_confirmed_at') or provider_user.get('confirmed_at')):
            form.add_error(None, 'Verify your email address before signing in.')
            return self.form_invalid(form)
        ratelimit.clear(request, 'login')
        login(
            request, supabase_user,
            backend='django.contrib.auth.backends.ModelBackend',
        )
        return redirect(self.get_success_url())

    def form_invalid(self, form):
        # Count failed credential checks, not merely missing/invalid form fields.
        if (not getattr(self, '_rate_blocked', False) and form.is_bound
                and form.cleaned_data.get('username')
                and form.cleaned_data.get('password') and form.get_user() is None):
            ratelimit.record(self.request, 'login')
        return super().form_invalid(form)

    def form_valid(self, form):
        ratelimit.clear(self.request, 'login')
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        demo_names = ('admin', 'manager', 'member')
        demo_accounts_available = (
            settings.DEBUG
            and User.objects.filter(username__in=demo_names, is_demo=True).count() == len(demo_names)
        )
        context['demo_accounts_available'] = demo_accounts_available
        return context


class AppLogoutView(LogoutView):
    next_page = reverse_lazy('accounts:home')


def signup(request):
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    workspace_data = request.session.get('workspace_signup_details')
    step = 'admin' if workspace_data else 'workspace'
    if request.method != 'POST':
        return _render_signup(request, step=step)

    reserved_slug = _pending_workspace_slug_for_request(request)
    if request.POST.get('step') == 'workspace':
        workspace_form = WorkspaceDetailsForm(
            request.POST, reserved_slug=reserved_slug,
        )
        if workspace_form.is_valid():
            request.session['workspace_signup_details'] = workspace_form.cleaned_data
            return _render_signup(
                request, step='admin', workspace_data=workspace_form.cleaned_data,
            )
        return _render_signup(
            request, step='workspace', workspace_form=workspace_form,
        )

    if request.POST.get('action') == 'back':
        return _render_signup(request, step='workspace', workspace_data=workspace_data)

    if not workspace_data:
        return redirect('accounts:signup')

    if not _record_limited_request(
        request, 'signup', limit=5, window=timedelta(hours=1),
    ):
        return _render_signup(
            request, step='admin', workspace_data=workspace_data, status=429,
            error='Too many workspace attempts. Please try again later.',
        )

    workspace_form = WorkspaceDetailsForm(
        workspace_data, reserved_slug=reserved_slug,
    )
    if not workspace_form.is_valid():
        request.session.pop('workspace_signup_details', None)
        return _render_signup(
            request, step='workspace', workspace_form=workspace_form,
        )

    form = WorkspaceAdminForm(request.POST)
    if not form.is_valid():
        return _render_signup(
            request, step='admin', admin_form=form, workspace_data=workspace_data,
        )

    if not settings.DEBUG and not settings.PUBLIC_BASE_URL:
        return _render_signup(
            request, step='admin', admin_form=form, workspace_data=workspace_data,
            error='Workspace email verification is not configured. Please try again later.',
            status=503,
        )

    now = timezone.now()
    PendingWorkspaceSignup.objects.filter(expires_at__lte=now).delete()
    signup_token = request.session.get('pending_workspace_signup_token')
    pending = None
    if signup_token:
        token_digest = hashlib.sha256(signup_token.encode('utf-8')).hexdigest()
        pending = PendingWorkspaceSignup.objects.filter(
            token_digest=token_digest,
            consumed_at__isnull=True,
            expires_at__gt=now,
        ).first()
        if pending and (
            pending.email.casefold() != form.cleaned_data['email'].casefold()
            or pending.organization_slug != workspace_data['organization_slug']
        ):
            pending.delete()
            pending = None
            signup_token = None

    if pending is None:
        signup_token = secrets.token_urlsafe(32)
        try:
            pending = PendingWorkspaceSignup.objects.create(
                token_digest=hashlib.sha256(signup_token.encode('utf-8')).hexdigest(),
                organization_name=workspace_data['organization_name'],
                organization_slug=workspace_data['organization_slug'],
                organization_type=workspace_data['organization_type'],
                team_size=workspace_data['team_size'],
                industry=workspace_data['industry'],
                timezone=workspace_data['timezone'],
                first_name=form.cleaned_data['first_name'],
                last_name=form.cleaned_data['last_name'],
                email=form.cleaned_data['email'],
                username=form.cleaned_data['username'],
                job_title=form.cleaned_data['job_title'],
                legal_acceptance_version=LEGAL_POLICY_VERSION,
                expires_at=now + timedelta(hours=1),
            )
        except IntegrityError:
            if (Organization.objects.filter(
                    slug=workspace_data['organization_slug'],
            ).exists() or PendingWorkspaceSignup.objects.filter(
                    organization_slug=workspace_data['organization_slug'],
            ).exists()):
                workspace_form.add_error(
                    'organization_slug',
                    'That workspace URL was just reserved. Please choose another one.',
                )
                return _render_signup(
                    request, step='workspace', workspace_form=workspace_form,
                )
            raise
        request.session['pending_workspace_signup_token'] = signup_token

    origin = settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')
    redirect_url = (
        f'{origin}{reverse("accounts:verify_signup")}?'
        f'{urlencode({"draft": signup_token})}'
    )
    try:
        result = supabase_auth.sign_up(
            form.cleaned_data['email'],
            form.cleaned_data['password1'],
            redirect_to=redirect_url,
            metadata={
                'first_name': form.cleaned_data['first_name'],
                'last_name': form.cleaned_data['last_name'],
                'username': form.cleaned_data['username'],
                'job_title': form.cleaned_data['job_title'],
            },
        )
    except supabase_auth.SupabaseAuthError as error:
        return _render_signup(
            request,
            step='admin',
            admin_form=form,
            workspace_data=workspace_data,
            error=error.public_message,
        )

    provider_user = result.get('user') or result
    if not provider_user.get('id'):
        return _render_signup(
            request,
            step='admin',
            admin_form=form,
            workspace_data=workspace_data,
            error='We could not confirm the sign-up response. Retry with the same details, or sign in if this email is already registered.',
        )

    request.session.pop('workspace_signup_details', None)
    request.session.pop('pending_workspace_signup_token', None)
    return render(request, 'accounts/signup_confirmation.html', {
        'email': form.cleaned_data['email'],
        'inbox': _webmail_link(form.cleaned_data['email']),
    })


WEBMAIL_PROVIDERS = {
    'gmail.com': ('Gmail', 'https://mail.google.com/'),
    'googlemail.com': ('Gmail', 'https://mail.google.com/'),
    'outlook.com': ('Outlook', 'https://outlook.live.com/mail/'),
    'hotmail.com': ('Outlook', 'https://outlook.live.com/mail/'),
    'live.com': ('Outlook', 'https://outlook.live.com/mail/'),
    'yahoo.com': ('Yahoo Mail', 'https://mail.yahoo.com/'),
    'icloud.com': ('iCloud Mail', 'https://www.icloud.com/mail/'),
    'proton.me': ('Proton Mail', 'https://mail.proton.me/'),
    'protonmail.com': ('Proton Mail', 'https://mail.proton.me/'),
}


def _webmail_link(email):
    """A shortcut to the person's webmail for well-known providers, else None."""
    provider = WEBMAIL_PROVIDERS.get(email.rsplit('@', 1)[-1].lower())
    return {'name': provider[0], 'url': provider[1]} if provider else None


def _render_signup(
    request, *, step, workspace_form=None, admin_form=None,
    workspace_data=None, error='', status=200,
):
    origin = settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')
    workspace_form = workspace_form or WorkspaceDetailsForm(
        initial=workspace_data or request.session.get('workspace_signup_details'),
    )
    context = {
        'step': step,
        'workspace_form': workspace_form,
        'admin_form': admin_form or WorkspaceAdminForm(),
        'workspace_data': workspace_data or request.session.get('workspace_signup_details'),
        'signup_error': error,
        'suggest_timezone': not bool(request.POST),
        'workspace_url_origin': origin,
        'workspace_url_host': origin.split('://', 1)[-1],
        'workspace_url_prefix': f'{origin}/w/',
    }
    return render(request, 'accounts/signup.html', context, status=status)


def _pending_workspace_slug_for_request(request):
    signup_token = request.session.get('pending_workspace_signup_token')
    if not signup_token:
        return None
    token_digest = hashlib.sha256(signup_token.encode('utf-8')).hexdigest()
    pending = PendingWorkspaceSignup.objects.filter(
        token_digest=token_digest,
        consumed_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).only('organization_slug').first()
    return pending.organization_slug if pending else None


@require_GET
def signup_slug_availability(request):
    if not _record_limited_request(
        request, 'slug', limit=30, window=timedelta(minutes=1),
    ):
        return JsonResponse({'available': False}, status=429)
    PendingWorkspaceSignup.objects.filter(expires_at__lte=timezone.now()).delete()
    slug = request.GET.get('slug', '').strip().lower()
    valid_format = (
        3 <= len(slug) <= 60
        and all(character.isalnum() or character == '-' for character in slug)
        and slug[0].isalnum()
        and slug[-1].isalnum()
        and '--' not in slug
    )
    reserved_slug = _pending_workspace_slug_for_request(request)
    reservations = PendingWorkspaceSignup.objects.filter(
        organization_slug=slug,
    )
    if reserved_slug:
        reservations = reservations.exclude(organization_slug=reserved_slug)
    available = (
        valid_format
        and slug == slugify(slug)
        and not Organization.objects.filter(slug=slug).exists()
        and not reservations.exists()
    )
    return JsonResponse({'available': bool(available)})


def workspace_entry(request, slug):
    organization = get_object_or_404(Organization, slug=slug)
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if request.user.organization_id != organization.pk:
        raise Http404
    return redirect('dashboard:home')


def verify_workspace_signup(request):
    if request.method == 'POST' and not _record_limited_request(
        request, 'verify', limit=10, window=timedelta(minutes=15),
    ):
        return render(
            request, 'accounts/signup_verification.html',
            {'verification_error': 'Too many verification attempts. Please wait and try again.'},
            status=429,
        )
    draft_token = request.GET.get('draft') if request.method == 'GET' else request.POST.get('draft')
    if not draft_token or len(draft_token) > 128:
        return render(
            request, 'accounts/signup_verification.html',
            {'verification_error': 'This verification link is invalid or has expired.'},
            status=400,
        )
    token_digest = hashlib.sha256(draft_token.encode('utf-8')).hexdigest()
    pending = PendingWorkspaceSignup.objects.filter(
        token_digest=token_digest,
        consumed_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).first()
    if pending is None:
        return render(
            request, 'accounts/signup_verification.html',
            {'verification_error': 'This verification link is invalid or has expired.'},
            status=400,
        )
    if request.method == 'GET':
        return render(request, 'accounts/signup_verification.html', {
            'draft_token': draft_token,
        })

    access_token = request.POST.get('access_token', '')
    if not access_token or len(access_token) > 8192:
        return render(request, 'accounts/signup_verification.html', {
            'draft_token': draft_token,
            'verification_error': 'Email verification could not be completed. Open the link from your email again.',
        }, status=400)
    try:
        provider_user = supabase_auth.get_user(access_token)
    except supabase_auth.SupabaseAuthError:
        return render(request, 'accounts/signup_verification.html', {
            'draft_token': draft_token,
            'verification_error': 'Email verification could not be completed. Open the link from your email again.',
        }, status=400)

    confirmed_at = provider_user.get('email_confirmed_at') or provider_user.get('confirmed_at')
    if (not confirmed_at
            or (provider_user.get('email') or '').casefold() != pending.email.casefold()):
        return render(request, 'accounts/signup_verification.html', {
            'draft_token': draft_token,
            'verification_error': 'This email address is not verified for this workspace signup.',
        }, status=400)
    try:
        auth_id = uuid.UUID(str(provider_user.get('id')))
    except (ValueError, TypeError, AttributeError):
        return render(request, 'accounts/signup_verification.html', {
            'draft_token': draft_token,
            'verification_error': 'Email verification could not be completed. Please contact support.',
        }, status=400)

    try:
        with transaction.atomic():
            pending = PendingWorkspaceSignup.objects.select_for_update().get(
                token_digest=token_digest,
                consumed_at__isnull=True,
                expires_at__gt=timezone.now(),
            )
            if User.objects.filter(
                Q(email__iexact=pending.email) | Q(supabase_auth_id=auth_id),
            ).exists():
                raise IntegrityError('The account is already linked.')
            username = pending.username or (
                f'{slugify(pending.email.split("@", 1)[0])[:138] or "user"}-'
                f'{secrets.token_hex(3)}'
            )
            organization = Organization.objects.create(
                name=pending.organization_name,
                slug=pending.organization_slug,
                organization_type=pending.organization_type,
                team_size=pending.team_size,
                industry=pending.industry,
                timezone=pending.timezone,
            )
            user = User(
                username=username,
                email=pending.email,
                first_name=pending.first_name,
                last_name=pending.last_name,
                organization=organization,
                supabase_auth_id=auth_id,
                role=Role.ADMIN,
                job_title=pending.job_title,
                is_staff=False,
                is_superuser=False,
                legal_acceptance_at=pending.created_at,
                legal_acceptance_version=pending.legal_acceptance_version,
            )
            user.set_unusable_password()
            user.save()
            pending.consumed_at = timezone.now()
            pending.save(update_fields=['consumed_at'])
    except (IntegrityError, PendingWorkspaceSignup.DoesNotExist):
        return render(request, 'accounts/signup_verification.html', {
            'draft_token': draft_token,
            'verification_error': 'This workspace signup could not be completed. The account or workspace URL may already exist.',
        }, status=409)

    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    request.session.pop('pending_workspace_signup_token', None)
    messages.success(
        request,
        f'Workspace created successfully. Welcome to WorkDesk, {user.display_name}!',
    )
    return redirect('dashboard:home')


@login_required
def profile(request):
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated successfully.')
            return redirect('accounts:profile')
    else:
        form = ProfileForm(instance=request.user)
    assigned = Task.objects.filter(
        assignee=request.user,
        project__organization_id=request.user.organization_id,
    )
    ctx = {
        'form': form,
        'assigned_count': assigned.count(),
        'done_count': assigned.filter(status=Task.Status.DONE).count(),
    }
    return render(request, 'accounts/profile.html', ctx)


# ---------------------------------------------------------------------------
# Admin-only User Management (custom UI — replaces Django admin for this task)
# ---------------------------------------------------------------------------

def _admin_only(request):
    """Return a redirect response if the user is not an admin, else None."""
    if not request.user.is_admin():
        messages.error(request, 'You do not have permission to manage users.')
        return redirect('dashboard:home')
    return None


def _admin_or_manager_only(request):
    if not (request.user.is_admin() or request.user.is_manager()):
        messages.error(request, 'Only administrators and managers can create accounts.')
        return redirect('dashboard:home')
    return None


def _another_active_admin_exists(excluding_user):
    return User.objects.filter(
        organization_id=excluding_user.organization_id,
        role=Role.ADMIN,
        is_active=True,
    ).exclude(pk=excluding_user.pk).exists()


@login_required
def user_list(request):
    guard = _admin_only(request)
    if guard:
        return guard

    q = request.GET.get('q', '').strip()[:100]
    role = request.GET.get('role', '').strip()
    if role not in dict(Role.choices):
        role = ''
    status = request.GET.get('status', '').strip()
    if status not in {'active', 'inactive'}:
        status = ''

    users = User.objects.filter(organization=request.user.organization).annotate(
        assigned_total=Count('assigned_tasks', distinct=True),
        assigned_done=Count('assigned_tasks', filter=Q(assigned_tasks__status=Task.Status.DONE), distinct=True),
    ).order_by('-is_active', 'role', 'first_name', 'username')

    if q:
        users = users.filter(
            Q(username__icontains=q) | Q(first_name__icontains=q)
            | Q(last_name__icontains=q) | Q(email__icontains=q)
        )
    if role:
        users = users.filter(role=role)
    if status == 'active':
        users = users.filter(is_active=True)
    elif status == 'inactive':
        users = users.filter(is_active=False)

    page_obj = Paginator(users, 25).get_page(request.GET.get('page'))
    workspace_users = User.objects.filter(organization=request.user.organization)
    total = workspace_users.count()
    stats = {
        'total': total,
        'active': workspace_users.filter(is_active=True).count(),
        'admins': workspace_users.filter(role=Role.ADMIN).count(),
        'managers': workspace_users.filter(role=Role.MANAGER).count(),
        'members': workspace_users.filter(role=Role.MEMBER).count(),
    }
    ctx = {
        'users': page_obj.object_list,
        'page_obj': page_obj,
        'stats': stats,
        'plan': request.user.organization.get_plan_display(),
        'seat_limit': request.user.organization.seat_limit,
        'seats_remaining': request.user.organization.seats_remaining,
        'can_add_user': request.user.organization.can_add_user,
        'roles': Role.choices,
        'filters': {'q': q, 'role': role, 'status': status},
    }
    return render(request, 'accounts/user_list.html', ctx)


@login_required
def user_create(request):
    manager_mode = request.user.is_manager()
    guard = _admin_or_manager_only(request)
    if guard:
        return guard
    if request.method == 'POST':
        form = UserCreateForm(
            request.POST, manager_mode=manager_mode,
            organization=request.user.organization,
        )
        invite_ready = True
        try:
            invitations.ensure_configured(request)
        except invitations.InvitationError as error:
            invite_ready = False
            form.add_error(None, error.public_message)
        if invite_ready and form.is_valid():
            user = None
            try:
                with transaction.atomic():
                    organization = Organization.objects.select_for_update().get(
                        pk=request.user.organization_id,
                    )
                    if not organization.can_add_user:
                        form.add_error(
                            None, organization_seat_limit_message(organization),
                        )
                    else:
                        user = form.save(organization=organization)
            except IntegrityError:
                if User.objects.filter(email__iexact=form.cleaned_data['email']).exists():
                    form.add_error('email', 'An account with this email already exists.')
                elif User.objects.filter(username__iexact=form.cleaned_data['username']).exists():
                    form.add_error('username', 'An account with this username already exists.')
                else:
                    raise
            else:
                if user is not None:
                    try:
                        invitations.send_account_email(request, user)
                    except invitations.InvitationError as error:
                        messages.warning(
                            request,
                            f'User “{user.display_name}” was created, but the invitation email '
                            f'could not be sent: {error.public_message} '
                            'An administrator can resend it from the Users page.',
                        )
                    else:
                        messages.success(
                            request,
                            f'User “{user.display_name}” created. We emailed {user.email} '
                            'a link to choose a password.',
                        )
                    return redirect('dashboard:home' if manager_mode else 'accounts:user_list')
    else:
        form = UserCreateForm(
            manager_mode=manager_mode, organization=request.user.organization,
        )
    return render(request, 'accounts/user_form.html',
                  {
                      'form': form,
                      'mode': 'create',
                      'is_manager': manager_mode,
                      'plan': request.user.organization.get_plan_display(),
                      'seat_limit': request.user.organization.seat_limit,
                      'seats_remaining': request.user.organization.seats_remaining,
                      'can_add_user': request.user.organization.can_add_user,
                  })


@login_required
def user_edit(request, pk):
    guard = _admin_only(request)
    if guard:
        return guard
    target = get_object_or_404(
        User, pk=pk, organization=request.user.organization,
    )
    if request.method == 'POST':
        form = AdminUserEditForm(request.POST, instance=target)
        if form.is_valid():
            if target == request.user and form.cleaned_data['role'] != Role.ADMIN:
                messages.error(request, 'You cannot change your own role away from Administrator.')
            elif target == request.user and not form.cleaned_data['is_active']:
                messages.error(request, 'You cannot deactivate your own account.')
            elif (
                target.role == Role.ADMIN and target.is_active
                and (form.cleaned_data['role'] != Role.ADMIN or not form.cleaned_data['is_active'])
                and not _another_active_admin_exists(target)
            ):
                messages.error(request, 'Keep at least one active Administrator account in the workspace.')
            else:
                try:
                    with transaction.atomic():
                        form.save()
                except IntegrityError:
                    form.add_error('email', 'An account with this email already exists.')
                else:
                    messages.success(request, f'User “{target.display_name}” updated.')
                    return redirect('accounts:user_list')
    else:
        form = AdminUserEditForm(instance=target)
    return render(request, 'accounts/user_form.html',
                  {'form': form, 'mode': 'edit', 'target': target})


@login_required
@require_POST
def user_toggle_active(request, pk):
    guard = _admin_only(request)
    if guard:
        return guard
    target = get_object_or_404(
        User, pk=pk, organization=request.user.organization,
    )
    if target == request.user:
        messages.error(request, 'You cannot deactivate your own account.')
    elif target.role == Role.ADMIN and target.is_active and not _another_active_admin_exists(target):
        messages.error(request, 'Keep at least one active Administrator account in the workspace.')
    else:
        with transaction.atomic():
            target.is_active = not target.is_active
            target.save(update_fields=['is_active'])
        state = 'activated' if target.is_active else 'deactivated'
        messages.success(request, f'{target.display_name} {state}.')
    return redirect('accounts:user_list')


@login_required
@require_POST
def user_delete(request, pk):
    guard = _admin_only(request)
    if guard:
        return guard
    target = get_object_or_404(
        User, pk=pk, organization=request.user.organization,
    )
    if target == request.user:
        messages.error(request, 'You cannot delete your own account.')
    elif target.role == Role.ADMIN and target.is_active and not _another_active_admin_exists(target):
        messages.error(request, 'You cannot delete the last active Administrator account.')
    elif (
        target.owned_projects.exists() or target.assigned_tasks.exists()
        or target.reported_tasks.exists() or target.activity_set.exists()
        or target.comment_set.exists() or target.attachment_set.exists()
    ):
        messages.error(request, 'This account has project or activity history. Deactivate it instead to preserve its data.')
    else:
        name = target.display_name
        with transaction.atomic():
            target.delete()
        messages.success(request, f'User “{name}” was deleted.')
    return redirect('accounts:user_list')


@login_required
def privacy_requests_admin(request):
    guard = _admin_only(request)
    if guard:
        return guard
    requests_page = Paginator(
        PrivacyRequest.objects.filter(user__organization=request.user.organization)
        .select_related('user'),
        25,
    ).get_page(
        request.GET.get('page')
    )
    return render(request, 'legal/privacy_requests_admin.html', {
        'requests_page': requests_page,
        'statuses': PrivacyRequest.Status.choices,
    })


@login_required
@require_POST
def privacy_request_update(request, pk):
    guard = _admin_only(request)
    if guard:
        return guard
    item = get_object_or_404(
        PrivacyRequest, pk=pk, user__organization=request.user.organization,
    )
    status = request.POST.get('status')
    if status not in dict(PrivacyRequest.Status.choices):
        messages.error(request, 'Choose a valid request status.')
    else:
        item.status = status
        item.save(update_fields=['status', 'updated_at'])
        messages.success(request, 'Privacy request status updated.')
    return redirect('accounts:privacy_requests_admin')


# ---------------------------------------------------------------------------
# Supabase password emails: invitations, resets and the set-password page
# ---------------------------------------------------------------------------

@login_required
@require_POST
def user_send_password_email(request, pk):
    """Admin action: (re)send the invitation or password-reset email."""
    guard = _admin_only(request)
    if guard:
        return guard
    target = get_object_or_404(User, pk=pk, organization=request.user.organization)
    if not invitations.is_invitable(target):
        messages.error(request, 'Only active, non-demo accounts with an email address can receive sign-in emails.')
        return redirect('accounts:user_list')
    if not ratelimit.hit(request, 'invite', limit=20, window=timedelta(hours=1)):
        messages.error(request, 'Too many emails were sent recently. Please try again later.')
        return redirect('accounts:user_list')
    try:
        invitations.send_account_email(request, target)
    except invitations.InvitationError as error:
        messages.error(request, f'The email could not be sent: {error.public_message}')
    else:
        kind = 'password reset' if target.supabase_auth_id else 'invitation'
        messages.success(request, f'Sent a {kind} email to {target.email}.')
    return redirect('accounts:user_list')


@login_required
@require_POST
def profile_password_email(request):
    """Let a signed-in person change their password through an email link."""
    if not invitations.is_invitable(request.user):
        messages.error(request, 'This account cannot receive password emails.')
        return redirect('accounts:profile')
    if not ratelimit.hit(request, 'forgot', limit=5, window=timedelta(hours=1)):
        messages.error(request, 'Too many emails were requested. Please try again later.')
        return redirect('accounts:profile')
    try:
        invitations.send_account_email(request, request.user)
    except invitations.InvitationError as error:
        messages.error(request, f'The email could not be sent: {error.public_message}')
    else:
        messages.success(request, f'We emailed {request.user.email} a link to set a new password.')
    return redirect('accounts:profile')


def forgot_password(request):
    form = ForgotPasswordForm(request.POST or None)
    if request.method == 'POST':
        if not ratelimit.hit(request, 'forgot', limit=5, window=timedelta(hours=1)):
            form.add_error(None, 'Too many requests. Please wait and try again later.')
            return render(request, 'accounts/forgot_password.html', {'form': form}, status=429)
        try:
            invitations.ensure_configured(request)
        except invitations.InvitationError as error:
            form.add_error(None, error.public_message)
            return render(request, 'accounts/forgot_password.html', {'form': form}, status=503)
        if form.is_valid():
            user = User.objects.filter(
                email__iexact=form.cleaned_data['email'], is_active=True, is_demo=False,
            ).first()
            if user:
                try:
                    invitations.send_account_email(request, user)
                except invitations.InvitationError:
                    # Same response either way, so the page never reveals
                    # which addresses have accounts.
                    logger.warning('Password email could not be sent for user %s', user.pk)
            return render(request, 'accounts/forgot_password.html', {
                'form': ForgotPasswordForm(), 'sent_to': form.cleaned_data['email'],
            })
    return render(request, 'accounts/forgot_password.html', {'form': form})


def _set_password_error(request, message, *, status=400):
    return render(request, 'accounts/set_password.html', {
        'form': SupabaseSetPasswordForm(), 'link_error': message,
    }, status=status)


def set_password(request):
    """Landing page for Supabase invitation and recovery links.

    Supabase puts the session in the URL fragment, which never reaches the
    server; the page's script copies it into the form. On submit the token is
    checked with Supabase, the password is changed there, and the WorkDesk
    account is linked to the Supabase user.
    """
    if request.method != 'POST':
        return render(request, 'accounts/set_password.html', {'form': SupabaseSetPasswordForm()})

    if not ratelimit.hit(request, 'setpw', limit=10, window=timedelta(minutes=15)):
        return _set_password_error(request, 'Too many attempts. Please wait and try again.', status=429)

    reopen = 'This link is invalid or has expired. Request a new one from the sign-in page.'
    access_token = request.POST.get('access_token', '')
    if not access_token or len(access_token) > 8192:
        return _set_password_error(request, reopen)
    try:
        provider_user = supabase_auth.get_user(access_token)
    except supabase_auth.SupabaseAuthError:
        return _set_password_error(request, reopen)
    # Only accept sessions that came from an email link: a password sign-up
    # alone (e.g. with email auto-confirm on) must not claim someone's account.
    if not supabase_auth.session_methods(access_token) & supabase_auth.EMAIL_LINK_METHODS:
        return _set_password_error(request, reopen)
    email = (provider_user.get('email') or '').strip()
    if not email or not (provider_user.get('email_confirmed_at') or provider_user.get('confirmed_at')):
        return _set_password_error(request, reopen)
    try:
        auth_id = uuid.UUID(str(provider_user.get('id')))
    except (ValueError, TypeError, AttributeError):
        return _set_password_error(request, reopen)

    user = (User.objects.filter(supabase_auth_id=auth_id).first()
            or User.objects.filter(supabase_auth_id__isnull=True, email__iexact=email).first())
    if user is None or not user.is_active or user.is_demo:
        return _set_password_error(
            request,
            'No active WorkDesk account uses this email address. Ask your workspace administrator for access.',
            status=404,
        )

    form = SupabaseSetPasswordForm(request.POST, user=user)
    if not form.is_valid():
        return render(request, 'accounts/set_password.html', {'form': form, 'account_email': email})
    try:
        supabase_auth.update_password(access_token, form.cleaned_data['password1'])
    except supabase_auth.SupabaseAuthError as error:
        form.add_error(None, error.public_message)
        return render(request, 'accounts/set_password.html', {'form': form, 'account_email': email})

    try:
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=user.pk)
            if user.supabase_auth_id not in (None, auth_id):
                raise IntegrityError('Account is linked to a different sign-in.')
            user.supabase_auth_id = auth_id
            # Supabase now owns the password; retire any legacy Django one.
            user.set_unusable_password()
            user.save(update_fields=['supabase_auth_id', 'password'])
    except IntegrityError:
        return _set_password_error(
            request, 'This sign-in is already linked to another WorkDesk account. Contact support.',
            status=409,
        )

    ratelimit.clear(request, 'login')
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    messages.success(request, 'Your password is set. Welcome to WorkDesk!')
    return redirect('dashboard:home')
