from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from accounts.models import User
from tasks.models import Task
from tasks.views import _visible_tasks
from dashboard.stats import TaskStats

from . import engine


@login_required
def assistant(request):
    # Every helper below only looks at open work, plus the standup's
    # "recently completed" list, so don't load the whole task history.
    stats = TaskStats(_visible_tasks(request.user))
    open_tasks = stats.open_tasks('assignee', 'project')
    members = User.objects.filter(organization_id=request.user.organization_id)
    if request.user.is_member():
        members = members.filter(pk=request.user.pk)

    my_recent_done = [task for task in stats.recently_completed(1, 'assignee', 'project')
                      if task.assignee_id == request.user.id]
    standup = engine.generate_standup(
        request.user,
        [t for t in open_tasks if t.assignee_id == request.user.id] + my_recent_done,
    )
    workload = engine.workload_analysis(members, open_tasks)
    focus_tasks = ([task for task in open_tasks if task.assignee_id == request.user.id]
                   if request.user.is_member() else open_tasks)

    ctx = {
        'standup': standup,
        'workload': workload,
        'focus_actions': engine.recommend_actions(request.user, focus_tasks),
        'features': [
            {'icon': 'fa-wand-magic-sparkles', 'color': '#6d28d9', 'title': 'Smart Priority',
             'text': 'Suggests priority from the task wording and deadline.'},
            {'icon': 'fa-tags', 'color': '#0ea5e9', 'title': 'Auto Category',
             'text': 'Detects Frontend, Backend, Database and more automatically.'},
            {'icon': 'fa-clock', 'color': '#0d9488', 'title': 'Effort Hint',
             'text': 'Suggests a rough hour estimate from the task wording.'},
            {'icon': 'fa-calendar-day', 'color': '#f59e0b', 'title': 'Natural Dates',
             'text': 'Type “next friday” or “in 3 days” and get a real date.'},
        ],
    }
    return render(request, 'ai_assistant/assistant.html', ctx)


@login_required
@require_POST
def analyze(request):
    """AJAX: analyze free text (title/description) and return suggestions."""
    title = request.POST.get('title', '')[:200]
    description = request.POST.get('description', '')[:5000]
    text = f'{title} {description}'
    due = engine.parse_natural_date(text)
    priority = engine.suggest_priority(text, due)
    return JsonResponse({
        'priority': priority,
        'priority_label': engine.dict_priority(priority),
        'category': engine.suggest_category(text),
        'estimated_hours': engine.estimate_effort(text),
        'due_date': due.isoformat() if due else None,
    })


@login_required
@require_POST
def parse_date(request):
    text = request.POST.get('text', '')[:500]
    parsed = engine.parse_natural_date(text)
    return JsonResponse({'date': parsed.isoformat() if parsed else None})
