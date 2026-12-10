"""
Lightweight, rule-based "AI" engine.

Everything here runs locally with zero external API keys. It uses keyword
heuristics, date math and simple scoring to mimic an AI assistant: priority
suggestions, category detection, effort estimates, risk analysis, natural
language date parsing, workload balancing and standup summaries.
"""
import re
from datetime import date, timedelta

from django.utils import timezone

# --- Keyword dictionaries -------------------------------------------------

PRIORITY_KEYWORDS = {
    'URGENT': ['urgent', 'asap', 'critical', 'production down', 'security', 'hotfix',
               'crash', 'breach', 'immediately', 'blocker', 'outage'],
    'HIGH': ['important', 'high', 'deadline', 'release', 'launch', 'payment', 'login',
             'bug', 'fix', 'broken', 'fail'],
    'LOW': ['someday', 'nice to have', 'minor', 'typo', 'cleanup', 'refactor later',
            'cosmetic', 'whenever'],
}

CATEGORY_KEYWORDS = {
    'Frontend': ['ui', 'button', 'css', 'layout', 'react', 'component', 'responsive',
                 'landing', 'page', 'style', 'animation'],
    'Backend': ['api', 'endpoint', 'server', 'auth', 'authentication', 'logic',
                'service', 'queue', 'webhook', 'integration'],
    'Database': ['database', 'db', 'sql', 'migration', 'schema', 'query', 'index', 'model'],
    'Design': ['design', 'mockup', 'wireframe', 'figma', 'prototype', 'icon', 'logo', 'brand'],
    'Testing': ['test', 'unit test', 'qa', 'coverage', 'e2e', 'regression', 'bug'],
    'DevOps': ['deploy', 'ci', 'cd', 'pipeline', 'docker', 'kubernetes', 'infra', 'monitoring'],
    'Docs': ['docs', 'documentation', 'readme', 'guide', 'tutorial', 'comment'],
}

EFFORT_KEYWORDS = {
    8: ['migration', 'refactor', 'architecture', 'integration', 'redesign', 'pipeline'],
    5: ['api', 'feature', 'implement', 'build', 'authentication', 'dashboard'],
    3: ['fix', 'update', 'add', 'bug', 'endpoint', 'form'],
    1: ['typo', 'copy', 'text', 'rename', 'color', 'cosmetic'],
}


def _text(task):
    return f'{task.title} {task.description}'.lower()


# --- Suggestions ----------------------------------------------------------

def suggest_priority(text, due_date=None):
    text = text.lower()
    for level in ('URGENT', 'HIGH', 'LOW'):
        for kw in PRIORITY_KEYWORDS[level]:
            if kw in text:
                return level
    # Fall back to urgency based on due date proximity.
    if due_date:
        days = (due_date - timezone.localdate()).days
        if days <= 1:
            return 'URGENT'
        if days <= 3:
            return 'HIGH'
        if days >= 21:
            return 'LOW'
    return 'MEDIUM'


def suggest_category(text):
    text = text.lower()
    best, best_hits = 'General', 0
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in text)
        if hits > best_hits:
            best, best_hits = category, hits
    return best


def estimate_effort(text):
    text = text.lower()
    for hours, keywords in EFFORT_KEYWORDS.items():
        if any(kw in text for kw in keywords):
            return hours
    return 2


def analyze_task(task):
    """Return an AI-style analysis dict for a single task."""
    text = _text(task)
    suggested_priority = suggest_priority(text, task.due_date)
    suggested_category = suggest_category(text)
    effort = task.estimate_hours or estimate_effort(text)

    tips = []
    risk = 'low'
    if task.is_overdue:
        risk = 'high'
        tips.append('This task is overdue — consider reassigning or bumping its priority.')
    elif task.due_date:
        days = (task.due_date - timezone.localdate()).days
        if 0 <= days <= 2 and task.status != task.Status.DONE:
            risk = 'medium'
            tips.append(f'Due in {days} day(s). Keep momentum to hit the deadline.')

    if not task.assignee:
        tips.append('No assignee yet — assign an owner so it does not stall.')
    if not task.description:
        tips.append('Add a short description so the assignee has full context.')
    if suggested_priority != task.priority:
        tips.append(f'Based on the wording, priority looks more like '
                    f'“{dict_priority(suggested_priority)}”.')
    if suggested_category != task.category:
        tips.append(f'This reads like a “{suggested_category}” task.')
    if not tips:
        tips.append('Looks healthy! Clear scope, owner and timeline.')

    confidence = 72 + (len(text) % 20)
    return {
        'suggested_priority': suggested_priority,
        'suggested_priority_label': dict_priority(suggested_priority),
        'suggested_category': suggested_category,
        'estimated_hours': effort,
        'risk': risk,
        'tips': tips,
        'confidence': min(confidence, 98),
    }


def dict_priority(value):
    return {'LOW': 'Low', 'MEDIUM': 'Medium', 'HIGH': 'High', 'URGENT': 'Urgent'}.get(value, value)


# --- Natural language date parsing ---------------------------------------

def parse_natural_date(text):
    """Turn phrases like 'tomorrow', 'next friday', 'in 3 days' into a date."""
    text = text.lower().strip()
    today = timezone.localdate()
    weekdays = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']

    if 'today' in text:
        return today
    if 'tomorrow' in text:
        return today + timedelta(days=1)
    if 'next week' in text:
        return today + timedelta(days=7)
    if 'next month' in text:
        return today + timedelta(days=30)

    m = re.search(r'in (\d+) day', text)
    if m:
        return today + timedelta(days=int(m.group(1)))
    m = re.search(r'in (\d+) week', text)
    if m:
        return today + timedelta(days=int(m.group(1)) * 7)

    for i, day in enumerate(weekdays):
        if day in text:
            ahead = (i - today.weekday()) % 7
            ahead = ahead or 7  # always in the future
            return today + timedelta(days=ahead)
    return None


# --- Workload & health ----------------------------------------------------

def workload_analysis(users, tasks):
    """Score each member's open workload and flag over/under-loaded people."""
    from tasks.models import Task

    open_statuses = [Task.Status.TODO, Task.Status.IN_PROGRESS, Task.Status.REVIEW]
    rows = []
    for user in users:
        user_tasks = [t for t in tasks if t.assignee_id == user.id and t.status in open_statuses]
        load = sum(t.priority_rank for t in user_tasks)
        rows.append({'user': user, 'open': len(user_tasks), 'load': load})
    if not rows:
        return {'rows': [], 'suggestion': 'No members to analyze yet.'}

    loads = [r['load'] for r in rows]
    avg = sum(loads) / len(loads)
    busiest = max(rows, key=lambda r: r['load'])
    lightest = min(rows, key=lambda r: r['load'])

    for r in rows:
        if r['load'] > avg * 1.4 and r['load'] > 0:
            r['status'] = ('Overloaded', 'danger')
        elif r['load'] < avg * 0.6:
            r['status'] = ('Available', 'success')
        else:
            r['status'] = ('Balanced', 'info')
    rows.sort(key=lambda r: r['load'], reverse=True)

    if busiest['load'] > lightest['load'] + 3:
        suggestion = (f"{busiest['user'].display_name} is carrying the heaviest load. "
                      f"Consider moving a task to {lightest['user'].display_name}.")
    else:
        suggestion = 'Workload is well balanced across the team. 👍'
    return {'rows': rows, 'suggestion': suggestion, 'average': round(avg, 1)}


def project_health(project):
    """Simple 0-100 health score with a human-readable verdict."""
    from tasks.models import Task

    tasks = list(project.tasks.all())
    total = len(tasks)
    if not total:
        return {'score': 100, 'label': 'No tasks yet', 'tone': 'info', 'overdue': 0}
    done = sum(1 for t in tasks if t.status == Task.Status.DONE)
    overdue = sum(1 for t in tasks if t.is_overdue)
    urgent_open = sum(1 for t in tasks
                      if t.priority == Task.Priority.URGENT and t.status != Task.Status.DONE)

    score = 100
    score -= (overdue / total) * 50
    score -= (urgent_open / total) * 25
    score += (done / total) * 10
    score = max(0, min(100, round(score)))

    if score >= 80:
        label, tone = 'On Track', 'success'
    elif score >= 55:
        label, tone = 'Needs Attention', 'warning'
    else:
        label, tone = 'At Risk', 'danger'
    return {'score': score, 'label': label, 'tone': tone, 'overdue': overdue,
            'urgent_open': urgent_open}


def generate_standup(user, tasks):
    """Generate a text standup summary for a user's tasks."""
    from tasks.models import Task

    today = timezone.localdate()
    done_recent = [t for t in tasks if t.status == Task.Status.DONE and t.completed_at
                   and timezone.localtime(t.completed_at).date() >= today - timedelta(days=1)]
    in_progress = [t for t in tasks if t.status == Task.Status.IN_PROGRESS]
    todo = [t for t in tasks if t.status == Task.Status.TODO]
    blockers = [t for t in tasks if t.is_overdue]
    in_progress.sort(key=lambda t: (-t.priority_rank, t.due_date or date.max))
    todo.sort(key=lambda t: (t.due_date or date.max, -t.priority_rank))
    done_recent.sort(key=lambda t: t.completed_at, reverse=True)

    lines = [f"Standup for {user.display_name} — {today:%b %d, %Y}", '']
    lines.append('✅ Recently completed:')
    lines += [f'   • {t.title}' for t in done_recent[:3]] or ['   • Nothing yet']
    lines.append('')
    lines.append('🚧 Working on:')
    lines += [f'   • {t.title} ({t.get_priority_display()})' for t in in_progress[:3]] or ['   • Nothing in progress']
    lines.append('')
    lines.append('🗓️ Up next:')
    lines += [f'   • {t.title}' for t in todo[:3]] or ['   • Backlog is clear']
    if blockers:
        lines.append('')
        lines.append('⛔ Blockers / overdue:')
        lines += [f'   • {t.title}' for t in blockers[:3]]
    return '\n'.join(lines)


def recommend_actions(user, tasks, limit=4):
    """Return explainable, deadline-first actions for a user's workspace."""
    from tasks.models import Task

    today = timezone.localdate()
    open_tasks = [task for task in tasks if task.status != Task.Status.DONE]

    def urgency(task):
        if task.is_overdue:
            return 0
        if task.due_date and task.due_date <= today + timedelta(days=2):
            return 1
        if task.priority == Task.Priority.URGENT:
            return 2
        if not task.assignee:
            return 3
        return 4

    open_tasks.sort(key=lambda task: (
        urgency(task), task.due_date or date.max, -task.priority_rank, task.pk or 0
    ))
    actions = []
    for task in open_tasks[:limit]:
        level = urgency(task)
        if level == 0:
            detail, tone = f"Past due · {task.due_date:%b} {task.due_date.day}", 'danger'
        elif level == 1:
            detail, tone = f"Due soon · {task.due_date:%b} {task.due_date.day}", 'warning'
        elif level == 2:
            detail, tone = 'Urgent priority', 'danger'
        elif level == 3:
            detail, tone = 'Needs an owner', 'info'
        else:
            detail, tone = task.get_status_display(), 'neutral'
        actions.append({'task': task, 'detail': detail, 'tone': tone})
    return actions
