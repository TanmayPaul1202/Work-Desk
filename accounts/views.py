from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.conf import settings
from django.core.paginator import Paginator
from django.core.mail import EmailMessage
from django.core.signing import salted_hmac
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.html import strip_tags
from datetime import timedelta
import logging
from django.views.decorators.http import require_POST

from tasks.models import Task

from .forms import (AdminUserCreateForm, AdminUserEditForm, ContactForm, LoginForm,
                    LEGAL_POLICY_VERSION, PolicyAcceptanceForm,
                    PrivacyRequestForm, ProfileForm, SignUpForm)
from .models import ContactRateLimit, PrivacyRequest, RateLimitAttempt, Role, User

logger = logging.getLogger(__name__)


def _record_limited_request(request, scope, *, limit, window):
    """Record an IP-scoped request using only a keyed digest, never the IP."""
    ip = request.META.get('REMOTE_ADDR', 'unknown')
    digest = salted_hmac(f'public-request-{scope}', ip, secret=settings.SECRET_KEY,
                         algorithm='sha256').hexdigest()
    now = timezone.now()
    cutoff = now - window
    RateLimitAttempt.objects.filter(created_at__lt=now - timedelta(hours=1)).delete()
    recent = RateLimitAttempt.objects.filter(
        scope=scope, ip_digest=digest, created_at__gte=cutoff,
    ).count()
    if recent >= limit:
        return False
    RateLimitAttempt.objects.create(scope=scope, ip_digest=digest)
    return True


def home(request):
    """Public landing page."""
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    return render(request, 'accounts/home.html')


def about(request):
    return render(request, 'accounts/about.html')


def contact(request):
    form = ContactForm(request.POST or None)
    cutoff = timezone.now() - timedelta(hours=1)
    ContactRateLimit.objects.filter(created_at__lt=cutoff).delete()
    if request.method == 'POST':
        ip = request.META.get('REMOTE_ADDR', 'unknown')
        digest = salted_hmac('contact-rate-limit', ip, secret=settings.SECRET_KEY,
                             algorithm='sha256').hexdigest()
        if ContactRateLimit.objects.filter(ip_digest=digest, created_at__gte=cutoff).count() >= 3:
            form.add_error(None, 'Please wait before sending another message.')
            return render(request, 'accounts/contact.html', {'form': form}, status=429)
        ContactRateLimit.objects.create(ip_digest=digest)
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
            messages.success(request, f'Your privacy request was recorded. Reference: {item.pk}.')
            return redirect('accounts:privacy_request')
    else:
        form = PrivacyRequestForm(initial=initial)
    return render(request, 'legal/privacy_request.html', {'form': form})


@login_required
def accept_policies(request):
    if request.user.legal_acceptance_at:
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

    def _ip_digest(self):
        ip = self.request.META.get('REMOTE_ADDR', 'unknown')
        return salted_hmac('login-rate-limit', ip, secret=settings.SECRET_KEY,
                           algorithm='sha256').hexdigest()

    def post(self, request, *args, **kwargs):
        self._rate_limit_digest = self._ip_digest()
        cutoff = timezone.now() - self.LOGIN_WINDOW
        RateLimitAttempt.objects.filter(created_at__lt=timezone.now() - timedelta(hours=1)).delete()
        if RateLimitAttempt.objects.filter(
            scope='login', ip_digest=self._rate_limit_digest, created_at__gte=cutoff
        ).count() >= self.LOGIN_LIMIT:
            self._rate_blocked = True
            messages.error(request, 'Too many sign-in attempts. Please wait 15 minutes and try again.')
            return self.form_invalid(self.get_form())
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        # Count failed credential checks, not merely missing/invalid form fields.
        if (not getattr(self, '_rate_blocked', False) and form.is_bound
                and form.cleaned_data.get('username')
                and form.cleaned_data.get('password') and form.get_user() is None):
            digest = getattr(self, '_rate_limit_digest', self._ip_digest())
            cutoff = timezone.now() - self.LOGIN_WINDOW
            RateLimitAttempt.objects.filter(scope='login', ip_digest=digest,
                                            created_at__lt=cutoff).delete()
            RateLimitAttempt.objects.create(scope='login', ip_digest=digest)
        return super().form_invalid(form)

    def form_valid(self, form):
        digest = getattr(self, '_rate_limit_digest', self._ip_digest())
        RateLimitAttempt.objects.filter(scope='login', ip_digest=digest).delete()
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
    if request.method == 'POST':
        if not _record_limited_request(
            request, 'signup', limit=10, window=timedelta(hours=1),
        ):
            messages.error(request, 'Too many account attempts. Please try again later.')
            form = SignUpForm(request.POST)
            return render(request, 'accounts/signup.html', {'form': form}, status=429)
        form = SignUpForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save()
            except IntegrityError:
                username = form.cleaned_data['username']
                email = form.cleaned_data['email']
                if User.objects.filter(username__iexact=username).exists():
                    form.add_error('username', 'That username is already in use. Please choose another one.')
                elif User.objects.filter(email__iexact=email).exists():
                    form.add_error('email', 'An account with this email already exists.')
                else:
                    form.add_error(None, 'We couldn’t create your account just now. Please try again.')
            else:
                login(request, user)
                messages.success(request, f'Account created successfully. Welcome to WorkDesk, {user.display_name}!')
                return redirect('dashboard:home')
        for field_name in form.errors:
            if field_name in form.fields:
                widget = form.fields[field_name].widget
                existing_classes = widget.attrs.get('class', '')
                if 'is-invalid' not in existing_classes.split():
                    widget.attrs['class'] = f'{existing_classes} is-invalid'.strip()
                widget.attrs['aria-invalid'] = 'true'
    else:
        form = SignUpForm()
    return render(request, 'accounts/signup.html', {'form': form})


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
    assigned = Task.objects.filter(assignee=request.user)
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


def _another_active_admin_exists(excluding_user):
    return User.objects.filter(role=Role.ADMIN, is_active=True).exclude(pk=excluding_user.pk).exists()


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

    users = User.objects.all().annotate(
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
    total = User.objects.count()
    stats = {
        'total': total,
        'active': User.objects.filter(is_active=True).count(),
        'admins': User.objects.filter(role=Role.ADMIN).count(),
        'managers': User.objects.filter(role=Role.MANAGER).count(),
        'members': User.objects.filter(role=Role.MEMBER).count(),
    }
    ctx = {
        'users': page_obj.object_list,
        'page_obj': page_obj,
        'stats': stats,
        'roles': Role.choices,
        'filters': {'q': q, 'role': role, 'status': status},
    }
    return render(request, 'accounts/user_list.html', ctx)


@login_required
def user_create(request):
    guard = _admin_only(request)
    if guard:
        return guard
    if request.method == 'POST':
        form = AdminUserCreateForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save()
            except IntegrityError:
                if User.objects.filter(email__iexact=form.cleaned_data['email']).exists():
                    form.add_error('email', 'An account with this email already exists.')
                else:
                    form.add_error('username', 'An account with this username already exists.')
            else:
                messages.success(request, f'User “{user.display_name}” created successfully.')
                return redirect('accounts:user_list')
    else:
        form = AdminUserCreateForm()
    return render(request, 'accounts/user_form.html',
                  {'form': form, 'mode': 'create'})


@login_required
def user_edit(request, pk):
    guard = _admin_only(request)
    if guard:
        return guard
    target = get_object_or_404(User, pk=pk)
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
    target = get_object_or_404(User, pk=pk)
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
    target = get_object_or_404(User, pk=pk)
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
    requests_page = Paginator(PrivacyRequest.objects.select_related('user'), 25).get_page(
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
    item = get_object_or_404(PrivacyRequest, pk=pk)
    status = request.POST.get('status')
    if status not in dict(PrivacyRequest.Status.choices):
        messages.error(request, 'Choose a valid request status.')
    else:
        item.status = status
        item.save(update_fields=['status', 'updated_at'])
        messages.success(request, 'Privacy request status updated.')
    return redirect('accounts:privacy_requests_admin')
