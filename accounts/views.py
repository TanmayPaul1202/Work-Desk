from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST

from tasks.models import Project, Task

from .forms import (AdminUserCreateForm, AdminUserEditForm, LoginForm,
                    ProfileForm, SignUpForm)
from .models import Role, User


def home(request):
    """Public landing page."""
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    stats = {
        'projects': Project.objects.count(),
        'tasks': Task.objects.count(),
        'done': Task.objects.filter(status=Task.Status.DONE).count(),
    }
    features = [
        {'icon': 'fa-diagram-project', 'color': '#6d28d9', 'title': 'Kanban Boards',
         'text': 'Drag-and-drop task boards with To Do, In Progress and Done columns.'},
        {'icon': 'fa-chart-pie', 'color': '#0ea5e9', 'title': 'Live Analytics',
         'text': 'Beautiful dashboards and charts that update as your team works.'},
        {'icon': 'fa-robot', 'color': '#e11d48', 'title': 'AI Assistant',
         'text': 'Smart priority, deadlines and standup summaries — no API key needed.'},
        {'icon': 'fa-users-gear', 'color': '#0d9488', 'title': 'Role-Based Themes',
         'text': 'Admins, Managers and Members each get a tailored, colorful workspace.'},
        {'icon': 'fa-bell', 'color': '#f59e0b', 'title': 'Activity Feed',
         'text': 'Track every comment, status change and update in real time.'},
        {'icon': 'fa-mobile-screen', 'color': '#7c3aed', 'title': 'Fully Responsive',
         'text': 'Works beautifully on desktop, tablet and mobile out of the box.'},
    ]
    return render(request, 'accounts/home.html', {'stats': stats, 'features': features})


def about(request):
    team = [
        {'name': 'Aarav Sharma', 'role': 'Product Lead', 'icon': 'fa-user-tie', 'color': '#6d28d9'},
        {'name': 'Isha Verma', 'role': 'Lead Engineer', 'icon': 'fa-user-gear', 'color': '#0d9488'},
        {'name': 'Kabir Rao', 'role': 'UX Designer', 'icon': 'fa-user-pen', 'color': '#e11d48'},
        {'name': 'Meera Nair', 'role': 'QA Specialist', 'icon': 'fa-user-check', 'color': '#0ea5e9'},
    ]
    return render(request, 'accounts/about.html', {'team': team})


class AppLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True


class AppLogoutView(LogoutView):
    next_page = reverse_lazy('accounts:home')


def signup(request):
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    if request.method == 'POST':
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f'Welcome aboard, {user.display_name}! Your workspace is ready.')
            return redirect('dashboard:home')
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


@login_required
def user_list(request):
    guard = _admin_only(request)
    if guard:
        return guard

    q = request.GET.get('q', '').strip()
    role = request.GET.get('role', '').strip()
    status = request.GET.get('status', '').strip()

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

    total = User.objects.count()
    stats = {
        'total': total,
        'active': User.objects.filter(is_active=True).count(),
        'admins': User.objects.filter(role=Role.ADMIN).count(),
        'managers': User.objects.filter(role=Role.MANAGER).count(),
        'members': User.objects.filter(role=Role.MEMBER).count(),
    }
    ctx = {
        'users': users,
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
            user = form.save()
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
            # Prevent an admin from removing their own admin role / access.
            if target == request.user and form.cleaned_data['role'] != Role.ADMIN:
                messages.error(request, 'You cannot change your own role away from Administrator.')
            elif target == request.user and not form.cleaned_data['is_active']:
                messages.error(request, 'You cannot deactivate your own account.')
            else:
                form.save()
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
    else:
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
    else:
        name = target.display_name
        target.delete()
        messages.success(request, f'User “{name}” was deleted.')
    return redirect('accounts:user_list')
