from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Organization, Role, User
from accounts.forms import LEGAL_POLICY_VERSION
from tasks.models import Project, Task
from .engine import generate_standup, recommend_actions


def create_user(*args, **kwargs):
    kwargs.setdefault(
        'organization',
        Organization.objects.get_or_create(name='Test workspace')[0],
    )
    kwargs.setdefault('legal_acceptance_at', timezone.now())
    kwargs.setdefault('legal_acceptance_version', LEGAL_POLICY_VERSION)
    return User.objects.create_user(*args, **kwargs)


class AssistantPrivacyTests(TestCase):
    def test_member_workload_contains_only_their_own_account(self):
        manager = create_user('manager', password='safe-password', role=Role.MANAGER)
        member = create_user('member', password='safe-password', role=Role.MEMBER)
        project = Project.objects.create(
            name='Project', key='PRJ', owner=manager,
            organization=manager.organization,
        )
        project.members.add(member)
        Task.objects.create(title='My task', project=project, assignee=member)
        self.client.force_login(member)

        response = self.client.get(reverse('ai_assistant:assistant'))

        self.assertEqual(response.status_code, 200)
        users = [row['user'] for row in response.context['workload']['rows']]
        self.assertEqual(users, [member])

    def test_assistant_analysis_requires_authentication(self):
        response = self.client.post(reverse('ai_assistant:analyze'), {'title': 'critical fix'})
        self.assertEqual(response.status_code, 302)

    def test_assistant_analysis_is_post_only(self):
        member = create_user('member', password='safe-password', role=Role.MEMBER)
        self.client.force_login(member)
        response = self.client.get(reverse('ai_assistant:analyze'))
        self.assertEqual(response.status_code, 405)

    def test_focus_recommendations_prioritize_overdue_tasks(self):
        manager = create_user('manager', password='safe-password', role=Role.MANAGER)
        member = create_user('member', password='safe-password', role=Role.MEMBER)
        project = Project.objects.create(
            name='Project', key='PRJ', owner=manager,
            organization=manager.organization,
        )
        overdue = Task.objects.create(title='Overdue', project=project, assignee=member,
                                      due_date=timezone.localdate() - timedelta(days=1))
        urgent = Task.objects.create(title='Urgent', project=project, assignee=member,
                                     priority=Task.Priority.URGENT)

        actions = recommend_actions(member, [urgent, overdue])

        self.assertEqual(actions[0]['task'], overdue)
        self.assertIn('Past due', actions[0]['detail'])

    def test_standup_reports_only_recently_completed_work(self):
        manager = create_user('manager', password='safe-password', role=Role.MANAGER)
        member = create_user('member', password='safe-password', role=Role.MEMBER)
        project = Project.objects.create(
            name='Project', key='PRJ', owner=manager,
            organization=manager.organization,
        )
        old_done = Task.objects.create(title='Old completion', project=project, assignee=member,
                                       status=Task.Status.DONE,
                                       completed_at=timezone.now() - timedelta(days=5))
        recent_done = Task.objects.create(title='Recent completion', project=project, assignee=member,
                                          status=Task.Status.DONE, completed_at=timezone.now())

        standup = generate_standup(member, [old_done, recent_done])

        self.assertIn('Recent completion', standup)
        self.assertNotIn('Old completion', standup)
