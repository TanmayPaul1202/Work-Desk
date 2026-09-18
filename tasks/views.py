from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from ai_assistant.engine import analyze_task

from .forms import AttachmentForm, CommentForm, ProjectForm, TaskForm
from .models import Activity, Project, Task, log_activity


def _visible_projects(user):
    if user.is_admin() or user.is_manager():
        return Project.objects.all()
    return Project.objects.filter(Q(members=user) | Q(owner=user)).distinct()


def _visible_tasks(user):
    if user.is_admin() or user.is_manager():
        return Task.objects.all()
    return Task.objects.filter(
        Q(project__members=user) | Q(project__owner=user) | Q(assignee=user)
    ).distinct()


@login_required
def project_list(request):
    projects = _visible_projects(request.user).annotate(
        total=Count('tasks', distinct=True),
        completed=Count('tasks', filter=Q(tasks__status=Task.Status.DONE), distinct=True),
    )
    can_manage = request.user.is_admin() or request.user.is_manager()
    return render(request, 'tasks/project_list.html',
                  {'projects': projects, 'can_manage': can_manage})


@login_required
def project_create(request):
    if not (request.user.is_admin() or request.user.is_manager()):
        messages.error(request, 'Only managers and admins can create projects.')
        return redirect('tasks:project_list')
    if request.method == 'POST':
        form = ProjectForm(request.POST)
        if form.is_valid():
            project = form.save(commit=False)
            project.owner = request.user
            project.save()
            form.save_m2m()
            project.members.add(request.user)
            log_activity(request.user, f'created project “{project.name}”',
                         icon='fa-folder-plus', project=project)
            messages.success(request, f'Project “{project.name}” created.')
            return redirect('tasks:board', project.pk)
    else:
        form = ProjectForm()
    return render(request, 'tasks/project_form.html', {'form': form, 'title': 'New Project'})


@login_required
def project_edit(request, pk):
    project = get_object_or_404(_visible_projects(request.user), pk=pk)
    if not (request.user.is_admin() or request.user == project.owner):
        messages.error(request, 'You cannot edit this project.')
        return redirect('tasks:board', project.pk)
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
            messages.success(request, 'Project updated.')
            return redirect('tasks:board', project.pk)
    else:
        form = ProjectForm(instance=project)
    return render(request, 'tasks/project_form.html',
                  {'form': form, 'title': f'Edit {project.name}', 'project': project})


@login_required
@ensure_csrf_cookie
def board(request, pk):
    project = get_object_or_404(_visible_projects(request.user), pk=pk)
    columns = []
    for value, label in Task.Status.choices:
        columns.append({
            'value': value,
            'label': label,
            'meta': Task.STATUS_META[value],
            'tasks': project.tasks.filter(status=value).select_related('assignee'),
        })
    return render(request, 'tasks/board.html', {'project': project, 'columns': columns})


@login_required
def task_list(request):
    tasks = _visible_tasks(request.user).select_related('project', 'assignee')
    status = request.GET.get('status')
    priority = request.GET.get('priority')
    category = request.GET.get('category')
    query = request.GET.get('q')
    mine = request.GET.get('mine')
    if status:
        tasks = tasks.filter(status=status)
    if priority:
        tasks = tasks.filter(priority=priority)
    if category:
        tasks = tasks.filter(category=category)
    if mine:
        tasks = tasks.filter(assignee=request.user)
    if query:
        tasks = tasks.filter(Q(title__icontains=query) | Q(description__icontains=query))
    ctx = {
        'tasks': tasks,
        'statuses': Task.Status.choices,
        'priorities': Task.Priority.choices,
        'categories': Task.CATEGORY_CHOICES,
        'filters': {'status': status, 'priority': priority, 'category': category,
                    'q': query or '', 'mine': mine},
    }
    return render(request, 'tasks/task_list.html', ctx)


@login_required
def task_detail(request, pk):
    task = get_object_or_404(_visible_tasks(request.user).select_related('project', 'assignee', 'reporter'), pk=pk)
    form = CommentForm()
    attachment_form = AttachmentForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'attachment':
            attachment_form = AttachmentForm(request.POST, request.FILES)
            if attachment_form.is_valid():
                att = attachment_form.save(commit=False)
                att.task = task
                att.uploaded_by = request.user
                att.save()
                log_activity(request.user, f'added an attachment to “{task.title}”',
                             icon='fa-paperclip', project=task.project, task=task)
                messages.success(request, 'Attachment added.')
                return redirect('tasks:detail', task.pk)
        else:
            form = CommentForm(request.POST)
            if form.is_valid():
                comment = form.save(commit=False)
                comment.task = task
                comment.author = request.user
                comment.save()
                log_activity(request.user, f'commented on “{task.title}”',
                             icon='fa-comment', project=task.project, task=task)
                messages.success(request, 'Comment added.')
                return redirect('tasks:detail', task.pk)

    ctx = {
        'task': task,
        'form': form,
        'attachment_form': attachment_form,
        'comments': task.comments.select_related('author'),
        'attachments': task.attachments.select_related('uploaded_by'),
        'ai': analyze_task(task),
        'can_edit': request.user.is_admin() or request.user.is_manager(),
    }
    return render(request, 'tasks/task_detail.html', ctx)


@login_required
def task_create(request):
    if not (request.user.is_admin() or request.user.is_manager()):
        messages.error(request, 'Only managers and admins can create and assign tasks.')
        return redirect('tasks:task_list')
    if request.method == 'POST':
        form = TaskForm(request.POST, user=request.user)
        if form.is_valid():
            task = form.save(commit=False)
            task.reporter = request.user
            task.save()
            log_activity(request.user, f'created task “{task.title}”',
                         icon='fa-plus', project=task.project, task=task)
            messages.success(request, 'Task created.')
            return redirect('tasks:detail', task.pk)
    else:
        initial = {}
        if request.GET.get('project'):
            initial['project'] = request.GET['project']
        if request.GET.get('status'):
            initial['status'] = request.GET['status']
        form = TaskForm(user=request.user, initial=initial)
    return render(request, 'tasks/task_form.html', {'form': form, 'title': 'New Task'})


@login_required
def task_edit(request, pk):
    task = get_object_or_404(_visible_tasks(request.user), pk=pk)
    if not (request.user.is_admin() or request.user.is_manager()):
        messages.error(request, 'Only managers and admins can edit tasks. You can still '
                                'update progress on the board, comment and add attachments.')
        return redirect('tasks:detail', task.pk)
    if request.method == 'POST':
        form = TaskForm(request.POST, instance=task, user=request.user)
        if form.is_valid():
            form.save()
            log_activity(request.user, f'updated task “{task.title}”',
                         icon='fa-pen', project=task.project, task=task)
            messages.success(request, 'Task updated.')
            return redirect('tasks:detail', task.pk)
    else:
        form = TaskForm(instance=task, user=request.user)
    return render(request, 'tasks/task_form.html',
                  {'form': form, 'title': f'Edit: {task.title}', 'task': task})


@login_required
@require_POST
def task_delete(request, pk):
    task = get_object_or_404(_visible_tasks(request.user), pk=pk)
    project_pk = task.project.pk
    title = task.title
    task.delete()
    messages.success(request, f'Task “{title}” deleted.')
    return redirect('tasks:board', project_pk)


@login_required
@require_POST
def task_move(request, pk):
    """AJAX endpoint used by the Kanban drag-and-drop."""
    task = get_object_or_404(_visible_tasks(request.user), pk=pk)
    new_status = request.POST.get('status')
    valid = dict(Task.Status.choices)
    if new_status not in valid:
        return JsonResponse({'ok': False, 'error': 'Invalid status'}, status=400)
    if task.status != new_status:
        task.status = new_status
        task.save()
        log_activity(request.user, f'moved “{task.title}” to {valid[new_status]}',
                     icon='fa-arrows-left-right', project=task.project, task=task)
    return JsonResponse({'ok': True, 'status': new_status,
                         'completed': task.status == Task.Status.DONE})


@login_required
def activity_feed(request):
    activities = Activity.objects.select_related('actor', 'project', 'task')[:100]
    return render(request, 'tasks/activity.html', {'activities': activities})
