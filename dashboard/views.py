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
# Small helpers
# --------------------------------------------------------------------------
def _delta(curr, prev):
    """Return (percent_change, is_up). Percent rounded to 1 decimal."""
    if prev == 0:
        pct = 100.0 if curr else 0.0
    else:
        pct = (curr - prev) / prev * 100.0
    return round(pct, 1), curr >= prev


def _count_between(tasks, field, start, end):
    n = 0
    for t in tasks:
        value = getattr(t, field)
        if value and start <= value < end:
            n += 1
    return n


def _monthly_trend(tasks, months=6):
    """Completed tasks per month for the last N months."""
    today = timezone.now().date().replace(day=1)
    buckets = []
    y, m = today.year, today.month
    seq = []
    for _ in range(months):
        seq.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    seq.reverse()
    label_by = {ym: 0 for ym in seq}
    for t in tasks:
        if t.completed_at:
            key = (t.completed_at.year, t.completed_at.month)
            if key in label_by:
                label_by[key] += 1
    import calendar
    labels = [calendar.month_abbr[m] for (y, m) in seq]
    data = [label_by[ym] for ym in seq]
    return {'labels': labels, 'data': data}


def _weekly_activity(tasks, days=7):
    today = timezone.now().date()
    span = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    created = {d: 0 for d in span}
    completed = {d: 0 for d in span}
    for t in tasks:
        cd = t.created_at.date()
        if cd in created:
            created[cd] += 1
        if t.completed_at:
            dd = t.completed_at.date()
            if dd in completed:
                completed[dd] += 1
    return {
        'labels': [d.strftime('%d %b') for d in span],
        'created': [created[d] for d in span],
        'completed': [completed[d] for d in span],
    }


def _availability(tasks, bar_count=46):
    total = len(tasks)
    counts = {s: 0 for s in STATUS_ORDER}
    for t in tasks:
        counts[t.status] = counts.get(t.status, 0) + 1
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


def _category_breakdown(tasks, top=5):
    counts = {}
    for t in tasks:
        counts[t.category] = counts.get(t.category, 0) + 1
    total = sum(counts.values()) or 1
    items = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:top]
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


def _rating_bars(projects_qs, tasks):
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


def _role_chart_data(tasks):
    today = timezone.now().date()
    days = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    completed_by_day = {day: 0 for day in days}
    for task in tasks:
        if task.completed_at and task.completed_at.date() in completed_by_day:
            completed_by_day[task.completed_at.date()] += 1

    status_labels = [label for _, label in Task.Status.choices]
    status_values = [sum(task.status == value for task in tasks) for value, _ in Task.Status.choices]
    priority_labels = [label for _, label in Task.Priority.choices]
    priority_values = [sum(task.priority == value for task in tasks) for value, _ in Task.Priority.choices]
    return {
        'trend': {
            'labels': [day.strftime('%d %b') for day in days],
            'data': [completed_by_day[day] for day in days],
        },
        'status': {
            'labels': status_labels,
            'data': status_values,
            'colors': ['#94a3b8', '#2f6bff', '#f59e0b', '#22c55e'],
        },
        'priority': {
            'labels': priority_labels,
            'data': priority_values,
            'colors': ['#22c55e', '#0ea5e9', '#f59e0b', '#e11d48'],
        },
    }


def _role_kpis(rows):
    return [
        {'label': label, 'value': value, 'icon': icon, 'color': color, 'sub': sub}
        for label, value, icon, color, sub in rows
    ]


def _project_health(projects, tasks):
    tasks_by_project = {}
    for task in tasks:
        tasks_by_project.setdefault(task.project_id, []).append(task)

    rows = []
    today = timezone.now().date()
    for project in projects:
        project_tasks = tasks_by_project.get(project.pk, [])
        total = len(project_tasks)
        done = sum(task.status == Task.Status.DONE for task in project_tasks)
        overdue = sum(
            1 for task in project_tasks
            if task.status != Task.Status.DONE and task.due_date and task.due_date < today
        )
        score = max(0, round(done / total * 100) - min(40, overdue * 10)) if total else 100
        if score >= 70:
            tone, label = 'success', 'On track'
        elif score >= 40:
            tone, label = 'warning', 'Needs attention'
        else:
            tone, label = 'danger', 'At risk'
        rows.append({'project': project, 'health': {'score': score, 'tone': tone, 'label': label}})
    return rows


def _kpis_and_hero(tasks):
    now = timezone.now()
    w1, w2 = now - timedelta(days=7), now - timedelta(days=14)

    total = len(tasks)
    done = sum(1 for t in tasks if t.status == Task.Status.DONE)
    in_progress = sum(1 for t in tasks if t.status == Task.Status.IN_PROGRESS)
    completion_rate = round(done / total * 100) if total else 0

    new_curr = _count_between(tasks, 'created_at', w1, now)
    new_prev = _count_between(tasks, 'created_at', w2, w1)
    done_curr = _count_between(tasks, 'completed_at', w1, now)
    done_prev = _count_between(tasks, 'completed_at', w2, w1)

    new_pct, new_up = _delta(new_curr, new_prev)
    done_pct, done_up = _delta(done_curr, done_prev)

    total_created_curr = new_curr
    hero_pct, hero_up = _delta(done_curr, done_prev)

    kpis = [
        {'label': 'New Tasks', 'value': new_curr, 'icon': 'fa-square-plus',
         'delta': new_pct, 'up': new_up, 'sub': 'from last week'},
        {'label': 'In Progress', 'value': in_progress, 'icon': 'fa-bolt',
         'delta': None, 'up': True,
         'sub': f'{round(in_progress / total * 100) if total else 0}% of all tasks'},
        {'label': 'Completed', 'value': done_curr, 'icon': 'fa-circle-check',
         'delta': done_pct, 'up': done_up, 'sub': 'week-over-week'},
    ]
    hero = {
        'value': done,
        'total': total,
        'delta': hero_pct,
        'up': hero_up,
        'rate': completion_rate,
    }
    return kpis, hero, completion_rate


# --------------------------------------------------------------------------
# Unified dashboard context (shared by every role)
# --------------------------------------------------------------------------
def _dashboard_context(request, tasks, projects_qs, *, scope_label, subtitle,
                       can_add, activity_qs, extra=None):
    kpis, hero, completion_rate = _kpis_and_hero(tasks)
    category_rows, category_donut = _category_breakdown(tasks)

    charts = {
        'trend6': _monthly_trend(tasks),
        'week': _weekly_activity(tasks),
        'category': category_donut,
        'gauge': {'value': completion_rate},
        **_role_chart_data(tasks),
    }

    active_tasks = sorted(
        [t for t in tasks if t.status != Task.Status.DONE],
        key=lambda t: (-t.priority_rank, t.due_date or timezone.now().date()),
    )[:6]
    focus_tasks = ([task for task in tasks if task.assignee_id == request.user.id]
                   if request.user.is_member() else tasks)

    ctx = {
        'greeting_name': request.user.first_name or request.user.username,
        'today': timezone.now(),
        'scope_label': scope_label,
        'subtitle': subtitle,
        'kpis': kpis,
        'hero': hero,
        'completion_rate': completion_rate,
        'availability': _availability(tasks),
        'category_rows': category_rows,
        'rating_bars': _rating_bars(projects_qs, tasks),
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
    tasks = list(Task.objects.filter(
        assignee=user, project__organization_id=user.organization_id,
    ).select_related('project'))
    projects_qs = _visible_projects(user).annotate(
        total=Count('tasks', distinct=True),
        completed=Count('tasks', filter=Q(tasks__status=Task.Status.DONE), distinct=True),
    )
    projects = list(projects_qs)
    today = timezone.now().date()
    open_tasks = [task for task in tasks if task.status != Task.Status.DONE]
    upcoming = sorted(
        [task for task in open_tasks if task.due_date],
        key=lambda task: task.due_date,
    )[:6]
    ctx = _dashboard_context(
        request, tasks, projects_qs,
        scope_label='My Workspace',
        subtitle='Your personal tasks, progress and upcoming deadlines.',
        can_add=False,
        activity_qs=Activity.objects.filter(actor=user).select_related('task'),
        extra={
            'standup': engine.generate_standup(user, tasks),
            'my_tasks': open_tasks[:6],
            'upcoming': upcoming,
            'projects': projects,
        },
    )
    completed = sum(task.status == Task.Status.DONE for task in tasks)
    ctx['kpis'] = _role_kpis([
        ('My Tasks', len(open_tasks), 'fa-list-check', BLUE, 'assigned to you'),
        ('Completed', completed, 'fa-circle-check', '#22c55e', 'all time'),
        ('Due Soon', sum(1 for task in open_tasks if task.due_date and task.due_date <= today + timedelta(days=7)), 'fa-calendar-day', '#f59e0b', 'within 7 days'),
        ('My Projects', len(projects), 'fa-diagram-project', '#8b5cf6', 'shared with you'),
    ])
    return render(request, 'dashboard/member.html', ctx)


def _manager_dashboard(request):
    user = request.user
    tasks = list(_visible_tasks(user).select_related('project', 'assignee'))
    projects_qs = _visible_projects(user).distinct()
    projects = list(projects_qs)
    project_ids = [project.pk for project in projects]
    members = list(User.objects.filter(
        organization_id=user.organization_id, role=Role.MEMBER,
    ).filter(
        Q(projects__in=projects) | Q(assigned_tasks__project_id__in=project_ids)
    ).distinct().order_by('first_name', 'username'))
    team_perf = []
    for member in members:
        member_tasks = [task for task in tasks if task.assignee_id == member.pk]
        done = sum(task.status == Task.Status.DONE for task in member_tasks)
        open_count = len(member_tasks) - done
        overdue = sum(
            1 for task in member_tasks
            if task.status != Task.Status.DONE and task.due_date
            and task.due_date < timezone.now().date()
        )
        rate = round(done / len(member_tasks) * 100) if member_tasks else 0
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
        request, tasks, projects_qs,
        scope_label='Team Dashboard',
        subtitle="Track your team's tasks, throughput and project health.",
        can_add=True,
        activity_qs=visible_activity,
        extra={
            'team_size': len(members), 'project_count': len(projects),
            'team_perf': team_perf, 'top_performer': top_performer,
            'workload': workload, 'project_health': _project_health(projects, tasks),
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
    tasks = list(Task.objects.filter(
        project__organization_id=organization_id,
    ).select_related('project', 'assignee'))
    projects_qs = Project.objects.filter(organization_id=organization_id)
    users_qs = User.objects.filter(organization_id=organization_id)
    user_count = users_qs.count()
    active_tasks = sum(task.status != Task.Status.DONE for task in tasks)
    completed_tasks = sum(task.status == Task.Status.DONE for task in tasks)
    ctx = _dashboard_context(
        request, tasks, projects_qs,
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
            'project_health': _project_health(list(projects_qs), tasks),
        },
    )
    ctx['kpis'] = _role_kpis([
        ('Total Users', user_count, 'fa-users', '#e11d48', 'all roles'),
        ('Projects', projects_qs.count(), 'fa-diagram-project', BLUE, 'in your workspace'),
        ('Open Tasks', active_tasks, 'fa-list-check', '#f59e0b', 'in progress or queued'),
        ('Completed', completed_tasks, 'fa-circle-check', '#22c55e', 'all time'),
    ])
    return render(request, 'dashboard/admin.html', ctx)
