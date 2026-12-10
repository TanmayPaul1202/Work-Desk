import json
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from accounts.models import Role, User
from ai_assistant import engine
from tasks.models import Activity, Project, Task
from tasks.views import _visible_projects, _visible_tasks

from .stats import TaskStats


# --------------------------------------------------------------------------
# Blue / white / yellow palette (matches the requested dashboard design)
# --------------------------------------------------------------------------
BLUE = '#2f6bff'
BLUE_LIGHT = '#dbe7ff'
YELLOW = '#d4e100'
DARK = '#0f172a'
GRAY = '#cbd5e1'
DONUT_PALETTE = [BLUE, YELLOW, '#94a3b8', DARK, '#7aa2ff', '#eab308', '#38bdf8']


def _script_json(value):
    """Serialize JSON safely inside a script element, including user strings."""
    return (json.dumps(value).replace('&', r'\u0026').replace('<', r'\u003C')
            .replace('>', r'\u003E'))

# Colours used for the "availability" barcode, keyed by task status.
STATUS_COLORS = {
    Task.Status.DONE: BLUE,
    Task.Status.IN_PROGRESS: YELLOW,
    Task.Status.REVIEW: DARK,
    Task.Status.TODO: GRAY,
}
STATUS_ORDER = [Task.Status.DONE, Task.Status.IN_PROGRESS, Task.Status.REVIEW, Task.Status.TODO]


# --------------------------------------------------------------------------
# Small helpers (all take a TaskStats; counting happens in the database)
# --------------------------------------------------------------------------
def _delta(curr, prev):
    """Return (percent_change, is_up). Percent rounded to 1 decimal."""
    if prev == 0:
        pct = 100.0 if curr else 0.0
    else:
        pct = (curr - prev) / prev * 100.0
    return round(pct, 1), curr >= prev


def _monthly_trend(stats):
    """Completed tasks per month for the last N months."""
    import calendar
    return {
        'labels': [calendar.month_abbr[m] for (_, m) in stats.month_keys],
        'data': [stats.completed_by_month.get(key, 0) for key in stats.month_keys],
    }


def _weekly_activity(stats, days=7):
    span = [stats.today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    return {
        'labels': [d.strftime('%d %b') for d in span],
        'created': [stats.created_by_day.get(d, 0) for d in span],
        'completed': [stats.completed_by_day.get(d, 0) for d in span],
    }


def _availability(stats, bar_count=46):
    total = stats.total
    counts = {s: stats.by_status.get(s, 0) for s in STATUS_ORDER}
    legend = [{
        'label': dict(Task.Status.choices)[s],
        'count': counts[s],
        'color': STATUS_COLORS[s],
    } for s in STATUS_ORDER]
    # Build the barcode: number of bars per status proportional to its share.
    bars = []
    if total:
        for s in STATUS_ORDER:
            n = round(counts[s] / total * bar_count)
            bars.extend([STATUS_COLORS[s]] * n)
    # Pad / trim to an even look.
    while len(bars) < bar_count:
        bars.append(GRAY)
    bars = bars[:bar_count]
    return {'total': total, 'legend': legend, 'bars': bars}


def _category_breakdown(stats, top=5):
    counts = stats.by_category
    total = sum(counts.values()) or 1
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    rows = []
    for i, (label, count) in enumerate(items):
        rows.append({
            'label': label,
            'count': count,
            'pct': round(count / total * 100),
            'color': DONUT_PALETTE[i % len(DONUT_PALETTE)],
        })
    donut = {
        'labels': [r['label'] for r in rows],
        'data': [r['count'] for r in rows],
        'colors': [r['color'] for r in rows],
    }
    return rows, donut


def _rating_bars(projects_qs):
    """Progress bars styled like the reference 'Overall Rating' list."""
    projects = list(projects_qs.annotate(
        t_total=Count('tasks', distinct=True),
        t_done=Count('tasks', filter=Q(tasks__status=Task.Status.DONE), distinct=True),
    ).order_by('-t_total')[:5])
    rows = []
    for i, p in enumerate(projects):
        pct = round(p.t_done / p.t_total * 100) if p.t_total else 0
        rows.append({
            'label': p.name,
            'pct': pct,
            'color': BLUE if i % 2 == 0 else YELLOW,
            'icon': p.icon,
        })
    return rows


def _role_chart_data(stats):
    days = [stats.today - timedelta(days=offset) for offset in range(13, -1, -1)]
    return {
        'trend': {
            'labels': [day.strftime('%d %b') for day in days],
            'data': [stats.completed_by_day.get(day, 0) for day in days],
        },
        'status': {
            'labels': [label for _, label in Task.Status.choices],
            'data': [stats.by_status.get(value, 0) for value, _ in Task.Status.choices],
            'colors': ['#94a3b8', '#2f6bff', '#f59e0b', '#22c55e'],
        },
        'priority': {
            'labels': [label for _, label in Task.Priority.choices],
            'data': [stats.by_priority.get(value, 0) for value, _ in Task.Priority.choices],
            'colors': ['#22c55e', '#0ea5e9', '#f59e0b', '#e11d48'],
        },
    }


def _role_kpis(rows):
    return [
        {'label': label, 'value': value, 'icon': icon, 'color': color, 'sub': sub}
        for label, value, icon, color, sub in rows
    ]


def _project_health(projects, stats):
    counts = stats.per_project()
    rows = []
    for project in projects:
        row = counts.get(project.pk, {'total': 0, 'done': 0, 'overdue': 0})
        total, done, overdue = row['total'], row['done'], row['overdue']
        score = max(0, round(done / total * 100) - min(40, overdue * 10)) if total else 100
        if score >= 70:
            tone, label = 'success', 'On track'
        elif score >= 40:
            tone, label = 'warning', 'Needs attention'
        else:
            tone, label = 'danger', 'At risk'
        rows.append({'project': project, 'health': {'score': score, 'tone': tone, 'label': label}})
    return rows


def _kpis_and_hero(stats):
    total, done, in_progress = stats.total, stats.done, stats.in_progress
    completion_rate = round(done / total * 100) if total else 0

    new_pct, new_up = _delta(stats.new_curr, stats.new_prev)
    done_pct, done_up = _delta(stats.done_curr, stats.done_prev)

    kpis = [
        {'label': 'New Tasks', 'value': stats.new_curr, 'icon': 'fa-square-plus',
         'delta': new_pct, 'up': new_up, 'sub': 'from last week'},
        {'label': 'In Progress', 'value': in_progress, 'icon': 'fa-bolt',
         'delta': None, 'up': True,
         'sub': f'{round(in_progress / total * 100) if total else 0}% of all tasks'},
        {'label': 'Completed', 'value': stats.done_curr, 'icon': 'fa-circle-check',
         'delta': done_pct, 'up': done_up, 'sub': 'week-over-week'},
    ]
    hero = {
        'value': done,
        'total': total,
        'delta': done_pct,
        'up': done_up,
        'rate': completion_rate,
    }
    return kpis, hero, completion_rate


# --------------------------------------------------------------------------
# Unified dashboard context (shared by every role)
# --------------------------------------------------------------------------
def _dashboard_context(request, stats, open_tasks, projects_qs, *, scope_label, subtitle,
                       can_add, activity_qs, extra=None):
    kpis, hero, completion_rate = _kpis_and_hero(stats)
    category_rows, category_donut = _category_breakdown(stats)

    charts = {
        'trend6': _monthly_trend(stats),
        'week': _weekly_activity(stats),
        'category': category_donut,
        'gauge': {'value': completion_rate},
        **_role_chart_data(stats),
    }

    active_tasks = sorted(
        open_tasks,
        key=lambda t: (-t.priority_rank, t.due_date or stats.today),
    )[:6]
    focus_tasks = ([task for task in open_tasks if task.assignee_id == request.user.id]
                   if request.user.is_member() else open_tasks)

    ctx = {
        'greeting_name': request.user.first_name or request.user.username,
        'today': timezone.now(),
        'scope_label': scope_label,
        'subtitle': subtitle,
        'kpis': kpis,
        'hero': hero,
        'completion_rate': completion_rate,
        'availability': _availability(stats),
        'category_rows': category_rows,
        'rating_bars': _rating_bars(projects_qs),
        'active_tasks': active_tasks,
        'focus_actions': engine.recommend_actions(request.user, focus_tasks),
        'can_add': can_add,
        'recent_activity': activity_qs[:6],
        'charts_json': _script_json(charts),
    }
    if extra:
        ctx.update(extra)
    return ctx


# --------------------------------------------------------------------------
# Role entry points
# --------------------------------------------------------------------------
@login_required
def home(request):
    user = request.user
    if user.is_member():
        return _member_dashboard(request)
    if user.is_manager():
        return _manager_dashboard(request)
    return _admin_dashboard(request)


def _member_dashboard(request):
    user = request.user
    stats = TaskStats(Task.objects.filter(
        assignee=user, project__organization_id=user.organization_id,
    ))
    open_tasks = stats.open_tasks('project', 'assignee')
    projects_qs = _visible_projects(user).annotate(
        total=Count('tasks', distinct=True),
        completed=Count('tasks', filter=Q(tasks__status=Task.Status.DONE), distinct=True),
    )
    projects = list(projects_qs)
    today = stats.today
    upcoming = sorted(
        [task for task in open_tasks if task.due_date],
        key=lambda task: task.due_date,
    )[:6]
    ctx = _dashboard_context(
        request, stats, open_tasks, projects_qs,
        scope_label='My Workspace',
        subtitle='Your personal tasks, progress and upcoming deadlines.',
        can_add=False,
        activity_qs=Activity.objects.filter(actor=user).select_related('task'),
        extra={
            'standup': engine.generate_standup(
                user, open_tasks + stats.recently_completed(1, 'project'),
            ),
            'my_tasks': open_tasks[:6],
            'upcoming': upcoming,
            'projects': projects,
        },
    )
    completed = stats.done
    ctx['kpis'] = _role_kpis([
        ('My Tasks', len(open_tasks), 'fa-list-check', BLUE, 'assigned to you'),
        ('Completed', completed, 'fa-circle-check', '#22c55e', 'all time'),
        ('Due Soon', sum(1 for task in open_tasks if task.due_date and task.due_date <= today + timedelta(days=7)), 'fa-calendar-day', '#f59e0b', 'within 7 days'),
        ('My Projects', len(projects), 'fa-diagram-project', '#8b5cf6', 'shared with you'),
    ])
    return render(request, 'dashboard/member.html', ctx)


def _manager_dashboard(request):
    user = request.user
    stats = TaskStats(_visible_tasks(user))
    open_tasks = stats.open_tasks('project', 'assignee')
    projects_qs = _visible_projects(user).distinct()
    projects = list(projects_qs)
    project_ids = [project.pk for project in projects]
    members = list(User.objects.filter(
        organization_id=user.organization_id, role=Role.MEMBER,
    ).filter(
        Q(projects__in=projects) | Q(assigned_tasks__project_id__in=project_ids)
    ).distinct().order_by('first_name', 'username'))
    per_assignee = stats.per_assignee()
    team_perf = []
    for member in members:
        counts = per_assignee.get(member.pk, {'total': 0, 'done': 0, 'overdue': 0})
        done, overdue = counts['done'], counts['overdue']
        open_count = counts['total'] - done
        rate = round(done / counts['total'] * 100) if counts['total'] else 0
        team_perf.append({
            'user': member, 'done': done, 'open': open_count,
            'overdue': overdue, 'rate': rate,
        })
    top_performer = max(
        (row for row in team_perf if row['done']),
        key=lambda row: (row['done'], row['rate']),
        default=None,
    )
    if top_performer:
        top_performer = {
            **top_performer,
            'user': top_performer['user'],
        }
    open_total = sum(row['open'] for row in team_perf)
    average = round(open_total / len(team_perf), 1) if team_perf else 0
    workload = {
        'average': average,
        'suggestion': (
            'Consider redistributing a few tasks to balance the team.'
            if average > 8 else 'Work is distributed across the team. Keep an eye on upcoming deadlines.'
        ),
    }
    visible_activity = Activity.objects.filter(
        Q(project_id__in=project_ids) | Q(task__project_id__in=project_ids)
    ).select_related('actor', 'task', 'project')
    ctx = _dashboard_context(
        request, stats, open_tasks, projects_qs,
        scope_label='Team Dashboard',
        subtitle="Track your team's tasks, throughput and project health.",
        can_add=True,
        activity_qs=visible_activity,
        extra={
            'team_size': len(members), 'project_count': len(projects),
            'team_perf': team_perf, 'top_performer': top_performer,
            'workload': workload, 'project_health': _project_health(projects, stats),
        },
    )
    ctx['kpis'] = _role_kpis([
        ('Team Members', len(members), 'fa-users', '#8b5cf6', 'in your projects'),
        ('Projects', len(projects), 'fa-diagram-project', BLUE, 'you manage'),
        ('Open Tasks', open_total, 'fa-list-check', '#f59e0b', 'assigned to members'),
        ('Overdue', sum(row['overdue'] for row in team_perf), 'fa-clock', '#e11d48', 'needs attention'),
    ])
    chart_data = json.loads(ctx['charts_json'])
    chart_data['workload'] = {
        'labels': [row['user'].display_name for row in team_perf],
        'data': [row['open'] for row in team_perf],
        'colors': [BLUE, '#8b5cf6', '#22c55e', '#f59e0b', '#0ea5e9'],
    }
    ctx['charts_json'] = _script_json(chart_data)
    return render(request, 'dashboard/manager.html', ctx)


def _admin_dashboard(request):
    organization_id = request.user.organization_id
    organization = request.user.organization
    stats = TaskStats(Task.objects.filter(project__organization_id=organization_id))
    open_tasks = stats.open_tasks('project', 'assignee')
    projects_qs = Project.objects.filter(organization_id=organization_id)
    users_qs = User.objects.filter(organization_id=organization_id)
    user_count = users_qs.count()
    active_tasks = stats.total - stats.done
    completed_tasks = stats.done
    ctx = _dashboard_context(
        request, stats, open_tasks, projects_qs,
        scope_label='Workspace Control Center',
        subtitle='A workspace-wide overview of users, projects and tasks.',
        can_add=True,
        activity_qs=Activity.objects.filter(
            actor__organization_id=organization_id,
        ).filter(
            Q(project__isnull=True) | Q(project__organization_id=organization_id),
        ).filter(
            Q(task__isnull=True) | Q(task__project__organization_id=organization_id),
        ).select_related('actor', 'task'),
        extra={
            'team_size': user_count,
            'project_count': projects_qs.count(),
            'user_count': user_count,
            'plan': organization.get_plan_display(),
            'seat_limit': organization.seat_limit,
            'seats_used': user_count,
            'seats_remaining': organization.seats_remaining,
            'users': users_qs.order_by('-date_joined')[:10],
            'role_counts': {
                'admins': users_qs.filter(role=Role.ADMIN).count(),
                'managers': users_qs.filter(role=Role.MANAGER).count(),
                'members': users_qs.filter(role=Role.MEMBER).count(),
            },
            'project_health': _project_health(list(projects_qs), stats),
        },
    )
    ctx['kpis'] = _role_kpis([
        ('Total Users', user_count, 'fa-users', '#e11d48', 'all roles'),
        ('Projects', projects_qs.count(), 'fa-diagram-project', BLUE, 'in your workspace'),
        ('Open Tasks', active_tasks, 'fa-list-check', '#f59e0b', 'in progress or queued'),
        ('Completed', completed_tasks, 'fa-circle-check', '#22c55e', 'all time'),
    ])
    return render(request, 'dashboard/admin.html', ctx)
