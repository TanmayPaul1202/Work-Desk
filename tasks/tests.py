from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Organization, Role, User
from accounts.forms import LEGAL_POLICY_VERSION
from django.utils import timezone

from .forms import AttachmentForm, ProjectForm, TaskForm
from .models import Activity, Attachment, Project, Task
import tempfile


def create_user(*args, **kwargs):
    kwargs.setdefault(
        'organization',
        Organization.objects.get_or_create(name='Test workspace')[0],
    )
    kwargs.setdefault('legal_acceptance_at', timezone.now())
    kwargs.setdefault('legal_acceptance_version', LEGAL_POLICY_VERSION)
    return User.objects.create_user(*args, **kwargs)


class TaskAuthorizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = create_user('admin', password='safe-password', role=Role.ADMIN)
        cls.manager = create_user('manager', password='safe-password', role=Role.MANAGER)
        cls.member = create_user('member', password='safe-password', role=Role.MEMBER)
        cls.outsider = create_user('outsider', password='safe-password', role=Role.MEMBER)
        cls.project = Project.objects.create(
            name='Project', key='PRJ', owner=cls.manager,
            organization=cls.manager.organization,
        )
        cls.project.members.add(cls.manager, cls.member)
        cls.task = Task.objects.create(title='Assigned task', project=cls.project,
                                       assignee=cls.member, reporter=cls.manager)
        cls.private_project = Project.objects.create(
            name='Private', key='PRV', owner=cls.manager,
            organization=cls.manager.organization,
        )
        cls.private_task = Task.objects.create(title='Private task', project=cls.private_project,
                                               reporter=cls.manager)

    def test_manager_task_form_excludes_projects_outside_their_membership(self):
        other_manager = create_user(
            'other-manager', password='safe-password', role=Role.MANAGER,
            organization=Organization.objects.create(name='Another workspace'),
        )
        outside_project = Project.objects.create(
            name='Outside', key='OUT', owner=other_manager,
            organization=other_manager.organization,
        )
        form = TaskForm(user=self.manager)
        self.assertNotIn(outside_project, form.fields['project'].queryset)
        self.assertIn(self.project, form.fields['project'].queryset)

    def test_task_pages_require_authentication(self):
        response = self.client.get(reverse('tasks:detail', args=[self.task.pk]))
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={reverse("tasks:detail", args=[self.task.pk])}')

    def test_member_cannot_view_task_outside_their_projects(self):
        self.client.force_login(self.outsider)
        response = self.client.get(reverse('tasks:detail', args=[self.private_task.pk]))
        self.assertEqual(response.status_code, 404)

    def test_workspace_admin_cannot_view_another_workspaces_project_or_task(self):
        other_workspace = Organization.objects.create(name='Separate company')
        other_manager = create_user(
            'separate-manager', password='safe-password', role=Role.MANAGER,
            organization=other_workspace,
        )
        project = Project.objects.create(
            name='Private company project', key='PRIVATE', owner=other_manager,
            organization=other_workspace,
        )
        task = Task.objects.create(title='Private company task', project=project)
        self.client.force_login(self.admin)

        self.assertEqual(
            self.client.get(reverse('tasks:board', args=[project.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('tasks:detail', args=[task.pk])).status_code,
            404,
        )

    def test_member_cannot_create_or_edit_tasks(self):
        self.client.force_login(self.member)
        create_response = self.client.post(reverse('tasks:task_create'), {
            'title': 'Unauthorized', 'project': self.project.pk,
        })
        edit_response = self.client.post(reverse('tasks:task_edit', args=[self.task.pk]), {
            'title': 'Changed', 'project': self.project.pk,
        })
        self.assertRedirects(create_response, reverse('tasks:task_list'))
        self.assertRedirects(edit_response, reverse('tasks:detail', args=[self.task.pk]))
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, 'Assigned task')

    def test_manager_can_create_and_edit_tasks(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('tasks:task_create'), {
            'title': 'New task', 'description': '', 'project': self.project.pk,
            'status': Task.Status.TODO, 'priority': Task.Priority.MEDIUM,
            'category': 'General', 'assignee': self.member.pk,
            'due_date': '', 'estimate_hours': 2,
        })
        self.assertEqual(response.status_code, 302)
        new_task = Task.objects.get(title='New task')

        response = self.client.post(reverse('tasks:task_edit', args=[new_task.pk]), {
            'title': 'Edited task', 'description': '', 'project': self.project.pk,
            'status': Task.Status.IN_PROGRESS, 'priority': Task.Priority.HIGH,
            'category': 'Backend', 'assignee': self.member.pk,
            'due_date': '', 'estimate_hours': 3,
        })
        self.assertEqual(response.status_code, 302)
        new_task.refresh_from_db()
        self.assertEqual(new_task.title, 'Edited task')
        self.assertEqual(new_task.status, Task.Status.IN_PROGRESS)

    def test_member_cannot_delete_task_but_manager_can(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:task_delete', args=[self.task.pk]))
        self.assertRedirects(response, reverse('tasks:detail', args=[self.task.pk]))
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())

        self.client.force_login(self.manager)
        response = self.client.post(reverse('tasks:task_delete', args=[self.task.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Task.objects.filter(pk=self.task.pk).exists())

    def test_member_can_move_only_assigned_tasks(self):
        self.client.force_login(self.member)
        allowed = self.client.post(reverse('tasks:task_move', args=[self.task.pk]), {
            'status': Task.Status.IN_PROGRESS,
        })
        denied = self.client.post(reverse('tasks:task_move', args=[self.private_task.pk]), {
            'status': Task.Status.DONE,
        })
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 404)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, Task.Status.IN_PROGRESS)

    def test_manager_can_move_task_in_their_project(self):
        # Managers' visible-task query uses DISTINCT; the move must not combine
        # it with SELECT ... FOR UPDATE (PostgreSQL rejects that).
        self.client.force_login(self.manager)
        response = self.client.post(reverse('tasks:task_move', args=[self.task.pk]), {
            'status': Task.Status.REVIEW, 'position': 0,
        })
        self.assertEqual(response.status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, Task.Status.REVIEW)

    def test_member_cannot_move_another_members_task_in_shared_project(self):
        other_task = Task.objects.create(title='Other assignment', project=self.project,
                                         assignee=self.outsider, reporter=self.manager)
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:task_move', args=[other_task.pk]), {
            'status': Task.Status.DONE,
        })
        self.assertEqual(response.status_code, 403)
        other_task.refresh_from_db()
        self.assertEqual(other_task.status, Task.Status.TODO)

    def test_activity_feed_does_not_show_unrelated_projects(self):
        Activity.objects.create(actor=self.manager, verb='visible event', task=self.task,
                                project=self.project)
        Activity.objects.create(actor=self.manager, verb='private event', task=self.private_task,
                                project=self.private_project)
        self.client.force_login(self.member)
        response = self.client.get(reverse('tasks:activity'))
        verbs = [activity.verb for activity in response.context['activities']]
        self.assertIn('visible event', verbs)
        self.assertNotIn('private event', verbs)

    def test_task_list_filters_and_paginates_visible_results(self):
        for index in range(26):
            Task.objects.create(title=f'Queued item {index}', project=self.project,
                                assignee=self.member, reporter=self.manager)
        self.client.force_login(self.manager)

        response = self.client.get(reverse('tasks:task_list'), {'q': 'Queued item', 'status': Task.Status.TODO})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['result_count'], 26)
        self.assertEqual(len(response.context['tasks']), 25)
        self.assertTrue(response.context['page_obj'].has_next())

    def test_project_list_filters_and_paginates_visible_projects(self):
        for index in range(10):
            Project.objects.create(
                name=f'Portfolio {index}', key=f'P{index}', owner=self.manager,
                organization=self.manager.organization,
            )
        self.client.force_login(self.manager)

        response = self.client.get(reverse('tasks:project_list'), {'q': 'Portfolio'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.count, 10)
        self.assertEqual(len(response.context['projects']), 9)
        self.assertTrue(response.context['page_obj'].has_next())

    def test_board_move_persists_position_and_rejects_bad_position(self):
        first = Task.objects.create(title='First target', project=self.project,
                                    status=Task.Status.IN_PROGRESS, reporter=self.manager)
        last = Task.objects.create(title='Last target', project=self.project,
                                   status=Task.Status.IN_PROGRESS, reporter=self.manager)
        self.client.force_login(self.admin)

        response = self.client.post(reverse('tasks:task_move', args=[self.task.pk]), {
            'status': Task.Status.IN_PROGRESS, 'position': '1',
        })

        self.assertEqual(response.status_code, 200)
        ordered_ids = list(Task.objects.filter(project=self.project,
                                               status=Task.Status.IN_PROGRESS)
                           .order_by('order', 'pk').values_list('pk', flat=True))
        self.assertEqual(ordered_ids, [first.pk, self.task.pk, last.pk])

        invalid = self.client.post(reverse('tasks:task_move', args=[self.task.pk]), {
            'status': Task.Status.DONE, 'position': 'not-a-number',
        })
        self.assertEqual(invalid.status_code, 400)

    def test_project_access_is_limited_to_members_and_owners(self):
        self.client.force_login(self.outsider)
        response = self.client.get(reverse('tasks:board', args=[self.project.pk]))
        self.assertEqual(response.status_code, 404)

    def test_project_edit_is_limited_to_owner_or_admin(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:project_edit', args=[self.project.pk]), {
            'name': 'Unauthorized edit', 'key': 'PRJ', 'description': '',
            'status': Project.Status.ACTIVE, 'color': '#6d28d9',
            'icon': 'fa-diagram-project', 'due_date': '',
        })
        self.assertRedirects(response, reverse('tasks:board', args=[self.project.pk]))
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Project')

    def test_comment_creation_is_limited_to_visible_tasks(self):
        self.client.force_login(self.member)
        allowed = self.client.post(reverse('tasks:detail', args=[self.task.pk]), {
            'body': 'Progress update',
        })
        denied = self.client.post(reverse('tasks:detail', args=[self.private_task.pk]), {
            'body': 'Private comment',
        })
        self.assertEqual(allowed.status_code, 302)
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(self.task.comments.count(), 1)

    def test_member_cannot_create_project(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:project_create'), {'name': 'No', 'key': 'NO'})
        self.assertRedirects(response, reverse('tasks:project_list'))
        self.assertFalse(Project.objects.filter(key='NO').exists())

    def test_project_keys_are_normalized_and_unique(self):
        form = ProjectForm(data={
            'name': 'Duplicate', 'key': 'prj', 'status': Project.Status.ACTIVE,
            'color': '#6d28d9', 'icon': 'fa-diagram-project', 'members': [self.member.pk],
            'due_date': '',
        }, user=self.manager)
        self.assertFalse(form.is_valid())
        self.assertIn('key', form.errors)


@override_settings(MAX_ATTACHMENT_SIZE=10 * 1024 * 1024)
class AttachmentSecurityTests(TestCase):
    def setUp(self):
        self._media_dir = tempfile.TemporaryDirectory()
        self._media_override = override_settings(MEDIA_ROOT=self._media_dir.name)
        self._media_override.enable()
        self.manager = create_user('manager', password='safe-password', role=Role.MANAGER)
        self.member = create_user('member', password='safe-password', role=Role.MEMBER)
        self.outsider = create_user('outsider', password='safe-password', role=Role.MEMBER)
        self.project = Project.objects.create(
            name='Uploads', key='UP', owner=self.manager,
            organization=self.manager.organization,
        )
        self.project.members.add(self.member)
        self.task = Task.objects.create(title='Upload work', project=self.project,
                                        assignee=self.member, reporter=self.manager)

    def tearDown(self):
        self._media_override.disable()
        self._media_dir.cleanup()

    def test_rejects_unsupported_extensions_and_mismatched_contents(self):
        unsupported = SimpleUploadedFile('malware.exe', b'MZ\x00payload')
        form = AttachmentForm(data={'note': ''}, files={'file': unsupported})
        self.assertFalse(form.is_valid())
        self.assertIn('file', form.errors)

        mismatch = SimpleUploadedFile('document.pdf', b'not a PDF')
        form = AttachmentForm(data={'note': ''}, files={'file': mismatch})
        self.assertFalse(form.is_valid())
        self.assertIn('file', form.errors)

    def test_rejects_oversized_file(self):
        oversized = SimpleUploadedFile('large.txt', b'a' * (10 * 1024 * 1024 + 1))
        form = AttachmentForm(data={'note': ''}, files={'file': oversized})
        self.assertFalse(form.is_valid())
        self.assertIn('file', form.errors)

    def test_upload_normalizes_filename_and_download_is_scoped(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:detail', args=[self.task.pk]), {
            'action': 'attachment', 'note': '',
            'file': SimpleUploadedFile('..\\unsafe name.pdf', b'%PDF-1.4\ncontent'),
        })
        self.assertEqual(response.status_code, 302)
        attachment = Attachment.objects.get(task=self.task)
        self.assertNotIn('..', attachment.file.name)
        self.assertNotIn(' ', attachment.file.name)
        self.assertNotIn('\\', attachment.file.name)

        download_url = reverse('tasks:attachment_download', args=[attachment.pk])
        download_response = self.client.get(download_url)
        self.assertEqual(download_response.status_code, 200)
        self.assertIn('attachment;', download_response['Content-Disposition'])
        # Consume via the test client's wrapper; calling close() directly fires
        # request_finished inside the test transaction and drops the PostgreSQL
        # connection.
        self.assertEqual(b''.join(download_response.streaming_content), b'%PDF-1.4\ncontent')

        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(download_url).status_code, 404)

    def test_generic_media_url_requires_login_and_task_visibility(self):
        attachment = Attachment.objects.create(task=self.task, uploaded_by=self.member,
                                               file=SimpleUploadedFile('note.txt', b'hello'))
        media_url = attachment.file.url
        self.assertEqual(self.client.get(media_url).status_code, 302)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(media_url).status_code, 404)

    def test_notes_may_be_attached_without_a_file(self):
        form = AttachmentForm(data={'note': 'Text update'})
        self.assertTrue(form.is_valid())

    def test_member_cannot_attach_work_to_another_members_task(self):
        other_task = Task.objects.create(title='Other work', project=self.project,
                                         assignee=self.outsider, reporter=self.manager)
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:detail', args=[other_task.pk]), {
            'action': 'attachment', 'note': 'unauthorized note',
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Attachment.objects.filter(task=other_task).exists())


class WorkspaceTimezoneTests(TestCase):
    """Dates follow Organization.timezone, not UTC."""

    def setUp(self):
        from datetime import datetime, timezone as dt_timezone
        self.org = Organization.objects.create(name='Kolkata team', timezone='Asia/Kolkata')
        self.user = create_user('ist', password='safe-password', role=Role.ADMIN,
                                organization=self.org)
        self.project = Project.objects.create(name='P', key='P', owner=self.user,
                                              organization=self.org)
        # 20:00 UTC on 10 Dec is already 01:30 on 11 Dec in India.
        self.utc_now = datetime(2026, 12, 10, 20, 0, tzinfo=dt_timezone.utc)

    def test_overdue_uses_the_workspace_day(self):
        from datetime import date
        from unittest.mock import patch
        from zoneinfo import ZoneInfo
        task = Task.objects.create(title='Due 10 Dec', project=self.project,
                                   due_date=date(2026, 12, 10))
        with patch('django.utils.timezone.now', return_value=self.utc_now):
            self.assertFalse(task.is_overdue)  # still 10 Dec in UTC
            with timezone.override(ZoneInfo('Asia/Kolkata')):
                self.assertTrue(task.is_overdue)  # 11 Dec in the workspace

    def test_middleware_activates_workspace_timezone_for_the_request(self):
        from django.test import RequestFactory
        from accounts.middleware import WorkspaceTimezoneMiddleware
        seen = []
        middleware = WorkspaceTimezoneMiddleware(
            lambda request: seen.append(timezone.get_current_timezone_name()))
        request = RequestFactory().get('/')
        request.user = self.user
        middleware(request)
        self.assertEqual(seen, ['Asia/Kolkata'])
        self.assertEqual(timezone.get_current_timezone_name(), 'UTC')  # reset afterwards

    def test_unknown_workspace_timezone_falls_back_to_utc(self):
        from django.test import RequestFactory
        from accounts.middleware import WorkspaceTimezoneMiddleware
        self.org.timezone = 'Not/AZone'
        self.org.save()
        seen = []
        middleware = WorkspaceTimezoneMiddleware(
            lambda request: seen.append(timezone.get_current_timezone_name()))
        request = RequestFactory().get('/')
        request.user = User.objects.get(pk=self.user.pk)
        middleware(request)
        self.assertEqual(seen, ['UTC'])

    def test_dashboard_counts_completions_on_the_workspace_day(self):
        import json
        from unittest.mock import patch
        from datetime import timedelta
        task = Task.objects.create(title='Done late', project=self.project,
                                   status=Task.Status.DONE)
        # Completed at 19:00 UTC on 10 Dec = 00:30 on 11 Dec in India.
        Task.objects.filter(pk=task.pk).update(completed_at=self.utc_now - timedelta(hours=1))
        self.client.force_login(self.user)
        with patch('django.utils.timezone.now', return_value=self.utc_now):
            charts = json.loads(self.client.get(reverse('dashboard:home')).context['charts_json'])
        trend = dict(zip(charts['trend']['labels'], charts['trend']['data']))
        self.assertEqual(trend['11 Dec'], 1)
        self.assertEqual(trend['10 Dec'], 0)

    def test_task_list_resets_unknown_category_filter(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('tasks:task_list'), {'category': 'Bogus'})
        self.assertEqual(response.context['filters']['category'], '')
