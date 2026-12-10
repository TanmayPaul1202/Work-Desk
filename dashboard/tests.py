from django.test import TestCase
from .views import _script_json


class DashboardJsonSecurityTests(TestCase):
    def test_script_json_escapes_html_delimiters(self):
        payload = _script_json({'label': '</script><script>alert(1)</script>&'})
        self.assertNotIn('</script>', payload)
        self.assertIn(r'\u003C/script\u003E', payload)
        self.assertIn(r'\u0026', payload)


class DashboardCountTests(TestCase):
    def test_manager_counts_are_not_inflated_by_visibility_joins(self):
        import json
        from django.urls import reverse
        from django.utils import timezone
        from accounts.forms import LEGAL_POLICY_VERSION
        from accounts.models import Organization, Role, User
        from tasks.models import Project, Task

        org = Organization.objects.create(name='Counts')
        def user(name, role):
            return User.objects.create_user(
                name, password='x', role=role, organization=org,
                legal_acceptance_at=timezone.now(), legal_acceptance_version=LEGAL_POLICY_VERSION)
        manager, member = user('mgr', Role.MANAGER), user('mem', Role.MEMBER)
        project = Project.objects.create(name='P', key='P', owner=manager, organization=org)
        # The manager reaches the project both as owner and as member.
        project.members.add(manager, member)
        Task.objects.create(title='open', project=project, assignee=member)
        Task.objects.create(title='done', project=project, assignee=member,
                            status=Task.Status.DONE)

        self.client.force_login(manager)
        ctx = self.client.get(reverse('dashboard:home')).context
        self.assertEqual(ctx['hero']['total'], 2)
        self.assertEqual(ctx['hero']['value'], 1)
        row = ctx['team_perf'][0]
        self.assertEqual((row['done'], row['open']), (1, 1))
        charts = json.loads(ctx['charts_json'])
        self.assertEqual(sum(charts['status']['data']), 2)
