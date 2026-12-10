from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
import mimetypes
from pathlib import PurePosixPath

from ai_assistant.engine import analyze_task
from accounts.models import User

from .forms import AttachmentForm, CommentForm, ProjectForm, TaskForm
from .models import Activity, Attachment, Project, Task, log_activity


def _visible_projects(user):
    projects = Project.objects.filter(organization_id=user.organization_id)
    if user.is_admin():
        return projects
    return projects.filter(Q(members=user) | Q(owner=user)).distinct()


def _visible_tasks(user):
    tasks = Task.objects.filter(project__organization_id=user.organization_id)
    if user.is_admin():
        return tasks
    if user.is_manager():
        return tasks.filter(project__in=_visible_projects(user)).distinct()
    return tasks.filter(
        Q(project__members=user) | Q(project__owner=user) | Q(assignee=user)
    ).distinct()


@login_required
def project_list(request):
    projects = _visible_projects(request.user).annotate(
        total=Count('tasks', distinct=True),
        completed=Count('tasks', filter=Q(tasks__status=Task.Status.DONE), distinct=True),
    ).prefetch_related('members')
    query = request.GET.get('q', '').strip()[:100]
    status = request.GET.get('status', '')
    if status not in dict(Project.Status.choices):
        status = ''
    if query:
        projects = projects.filter(Q(name__icontains=query) | Q(key__icontains=query)
                                   | Q(description__icontains=query))
    if status in dict(Project.Status.choices):
        projects = projects.filter(status=status)
    sort = request.GET.get('sort', 'recent')
    ordering = {'recent': '-created_at', 'name': 'name', 'due': 'due_date'}.get(sort, '-created_at')
    if sort not in {'recent', 'name', 'due'}:
        sort = 'recent'
    projects = projects.order_by(ordering, 'pk')
    page_obj = Paginator(projects, 9).get_page(request.GET.get('page'))
    can_manage = request.user.is_admin() or request.user.is_manager()
    return render(request, 'tasks/project_list.html',
                  {'projects': page_obj.object_list, 'page_obj': page_obj,
                   'can_manage': can_manage,
                   'project_statuses': Project.Status.choices,
                   'filters': {'q': query, 'status': status, 'sort': sort}})


@login_required
def project_create(request):
    if not (request.user.is_admin() or request.user.is_manager()):
        messages.error(request, 'Only managers and admins can create projects.')
        return redirect('tasks:project_list')
    if request.method == 'POST':
        form = ProjectForm(request.POST, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                project = form.save(commit=False)
                project.owner = request.user
                project.organization = request.user.organization
                project.save()
                form.save_m2m()
                project.members.add(request.user)
                log_activity(request.user, f'created project “{project.name}”',
                             icon='fa-folder-plus', project=project)
            messages.success(request, f'Project “{project.name}” created.')
            return redirect('tasks:board', project.pk)
    else:
        form = ProjectForm(user=request.user)
    return render(request, 'tasks/project_form.html', {'form': form, 'title': 'New Project'})


@login_required
def project_edit(request, pk):
    project = get_object_or_404(_visible_projects(request.user), pk=pk)
    if not (request.user.is_admin() or request.user == project.owner):
        messages.error(request, 'You cannot edit this project.')
        return redirect('tasks:board', project.pk)
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                project = form.save()
                log_activity(request.user, f'updated project “{project.name}”',
                             icon='fa-pen', project=project)
            messages.success(request, 'Project updated.')
            return redirect('tasks:board', project.pk)
    else:
        form = ProjectForm(instance=project, user=request.user)
    return render(request, 'tasks/project_form.html',
                  {'form': form, 'title': f'Edit {project.name}', 'project': project})


@login_required
@ensure_csrf_cookie
def board(request, pk):
    project = get_object_or_404(_visible_projects(request.user).annotate(
        total=Count('tasks', distinct=True),
        completed=Count('tasks', filter=Q(tasks__status=Task.Status.DONE), distinct=True),
    ), pk=pk)
    can_manage = request.user.is_admin() or request.user.is_manager()
    columns = []
    for value, label in Task.Status.choices:
        columns.append({
            'value': value,
            'label': label,
            'meta': Task.STATUS_META[value],
            'tasks': project.tasks.filter(status=value).select_related('assignee').prefetch_related('attachments'),
        })
    return render(request, 'tasks/board.html', {
        'project': project, 'columns': columns, 'can_manage': can_manage,
    })


@login_required
def task_list(request):
    tasks = _visible_tasks(request.user).select_related('project', 'assignee')
    status = request.GET.get('status', '')
    priority = request.GET.get('priority', '')
    category = request.GET.get('category', '')
    query = request.GET.get('q', '').strip()[:100]
    mine = request.GET.get('mine') == '1'
    if status in dict(Task.Status.choices):
        tasks = tasks.filter(status=status)
    else:
        status = ''
    if priority in dict(Task.Priority.choices):
        tasks = tasks.filter(priority=priority)
    else:
        priority = ''
    if category in dict(Task.CATEGORY_CHOICES):
        tasks = tasks.filter(category=category)
    else:
        category = ''
    if mine:
        tasks = tasks.filter(assignee=request.user)
    if query:
        tasks = tasks.filter(Q(title__icontains=query) | Q(description__icontains=query))
    page_obj = Paginator(tasks.order_by('due_date', '-priority', '-updated_at'), 25).get_page(
        request.GET.get('page')
    )
    ctx = {
        'tasks': page_obj.object_list,
        'page_obj': page_obj,
        'result_count': page_obj.paginator.count,
        'can_manage': request.user.is_admin() or request.user.is_manager(),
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
            if not (request.user.is_admin() or request.user.is_manager()) and task.assignee_id != request.user.id:
                messages.error(request, 'You can only attach work to tasks assigned to you.')
                return redirect('tasks:detail', task.pk)
            attachment_form = AttachmentForm(request.POST, request.FILES)
            if attachment_form.is_valid():
                att = attachment_form.save(commit=False)
                att.task = task
                att.uploaded_by = request.user
                attachment_saved = False
                try:
                    with transaction.atomic():
                        att.save()
                        attachment_saved = True
                        log_activity(request.user, f'added an attachment to “{task.title}”',
                                     icon='fa-paperclip', project=task.project, task=task)
                except Exception:
                    if attachment_saved and att.file:
                        att.file.delete(save=False)
                    raise
                messages.success(request, 'Attachment added.')
                return redirect('tasks:detail', task.pk)
        else:
            form = CommentForm(request.POST)
            if form.is_valid():
                comment = form.save(commit=False)
                comment.task = task
                comment.author = request.user
                with transaction.atomic():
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
            with transaction.atomic():
                task = form.save(commit=False)
                task.reporter = request.user
                task.save()
                if task.assignee_id:
                    task.project.members.add(task.assignee_id)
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
            with transaction.atomic():
                task = form.save()
                if task.assignee_id:
                    task.project.members.add(task.assignee_id)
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
    if not (request.user.is_admin() or request.user.is_manager()):
        messages.error(request, 'Only managers and admins can delete tasks.')
        return redirect('tasks:detail', task.pk)
    project_pk = task.project.pk
    title = task.title
    project = task.project
    with transaction.atomic():
        task.delete()
        log_activity(request.user, f'deleted task “{title}”',
                     icon='fa-trash', project=project)
    messages.success(request, f'Task “{title}” deleted.')
    return redirect('tasks:board', project_pk)


@login_required
@require_POST
def task_move(request, pk):
    """Move or reorder a task in a board column using a transaction."""
    new_status = request.POST.get('status')
    valid = dict(Task.Status.choices)
    if new_status not in valid:
        return JsonResponse({'ok': False, 'error': 'Invalid status'}, status=400)
    try:
        position = int(request.POST.get('position', 0))
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'Invalid position'}, status=400)
    if position < 0:
        return JsonResponse({'ok': False, 'error': 'Invalid position'}, status=400)

    # Check visibility without locking: _visible_tasks() may use DISTINCT,
    # which PostgreSQL does not allow together with SELECT ... FOR UPDATE.
    visible = _visible_tasks(request.user).filter(pk=pk).values('project_id').first()
    if visible is None:
        raise Http404

    with transaction.atomic():
        # Lock the project first, then the task, so concurrent moves on the
        # same board always acquire locks in the same order.
        Project.objects.select_for_update().get(pk=visible['project_id'])
        task = get_object_or_404(Task.objects.select_for_update(), pk=pk,
                                 project_id=visible['project_id'])
        if not (request.user.is_admin() or request.user.is_manager()) and task.assignee_id != request.user.id:
            return JsonResponse({'ok': False, 'error': 'You can only update tasks assigned to you.'}, status=403)
        old_status = task.status
        target = list(task.project.tasks.filter(status=new_status).exclude(pk=task.pk).order_by('order', 'pk'))
        position = min(position, len(target))
        target.insert(position, task)
        task.status = new_status
        task.order = position
        task.save(update_fields=['status', 'order', 'completed_at', 'updated_at'])

        for index, row in enumerate(target):
            row.order = index
        Task.objects.bulk_update(target, ['order'])

        if old_status != new_status:
            old_column = list(task.project.tasks.filter(status=old_status).order_by('order', 'pk'))
            for index, row in enumerate(old_column):
                row.order = index
            Task.objects.bulk_update(old_column, ['order'])
            log_activity(request.user, f'moved “{task.title}” to {valid[new_status]}',
                         icon='fa-arrows-left-right', project=task.project, task=task)

    return JsonResponse({'ok': True, 'status': new_status,
                         'position': position, 'completed': new_status == Task.Status.DONE})


@login_required
def activity_feed(request):
    visible_tasks = _visible_tasks(request.user).values('pk')
    visible_projects = _visible_projects(request.user).values('pk')
    activities = Activity.objects.filter(
        Q(task_id__in=visible_tasks) | Q(project_id__in=visible_projects)
    ).select_related(
        'actor', 'project', 'task'
    )[:100]
    return render(request, 'tasks/activity.html', {'activities': activities})


@login_required
@require_GET
def attachment_download(request, pk):
    attachment = get_object_or_404(Attachment.objects.select_related('task'), pk=pk)
    if not _visible_tasks(request.user).filter(pk=attachment.task_id).exists():
        raise Http404
    return _serve_upload(attachment.file, attachment.filename, as_attachment=True)


@login_required
@require_GET
def protected_media(request, path):
    """Serve media only to signed-in users authorized for its owning object."""
    attachment = Attachment.objects.select_related('task').filter(file=path).first()
    if attachment:
        if not _visible_tasks(request.user).filter(pk=attachment.task_id).exists():
            raise Http404
        inline = attachment.is_image and not attachment.filename.lower().endswith('.svg')
        return _serve_upload(attachment.file, attachment.filename, as_attachment=not inline)

    if path.startswith('avatars/'):
        user = User.objects.filter(
            avatar=path, organization_id=request.user.organization_id,
        ).first()
        if user:
            return _serve_upload(user.avatar, PurePosixPath(path).name, as_attachment=False)
    raise Http404


def _serve_upload(field_file, filename, *, as_attachment):
    try:
        field_file.open('rb')
    except (FileNotFoundError, OSError, ValueError):
        raise Http404
    content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    response = FileResponse(field_file, as_attachment=as_attachment,
                            filename=PurePosixPath(filename).name,
                            content_type=content_type)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response
