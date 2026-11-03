from django.test import TestCase, override_settings
from django.urls import reverse
from django.core.management import call_command

from tasks.models import Project, Task
from .models import RateLimitAttempt, Role, User
from .forms import LEGAL_POLICY_VERSION
from django.utils import timezone


def create_user(*args, **kwargs):
    kwargs.setdefault('legal_acceptance_at', timezone.now())
    kwargs.setdefault('legal_acceptance_version', LEGAL_POLICY_VERSION)
    return User.objects.create_user(*args, **kwargs)


class AccountSecurityTests(TestCase):
    def test_signup_and_privacy_request_routes_are_rate_limited(self):
        for _ in range(10):
            self.assertEqual(self.client.post(reverse('accounts:signup'), {}).status_code, 200)
        signup_limited = self.client.post(reverse('accounts:signup'), {})
        self.assertEqual(signup_limited.status_code, 429)
        self.assertEqual(RateLimitAttempt.objects.filter(scope='signup').count(), 10)

        privacy_data = {
            'name': 'Test User', 'email': 'test@example.test',
            'kind': 'ACCESS', 'details': 'Please provide my account data.',
            'consent': 'on',
        }
        for _ in range(5):
            self.assertEqual(self.client.post(reverse('accounts:privacy_request'), privacy_data).status_code, 302)
        privacy_limited = self.client.post(reverse('accounts:privacy_request'), privacy_data)
        self.assertEqual(privacy_limited.status_code, 429)
        self.assertEqual(RateLimitAttempt.objects.filter(scope='privacy').count(), 5)

    @override_settings(DEBUG=False)
    def test_demo_accounts_cannot_sign_in_when_debug_is_disabled(self):
        User.objects.create_user(
            'demo-admin', password='public-demo-password', role=Role.ADMIN, is_demo=True,
        )
        response = self.client.post(reverse('accounts:login'), {
            'username': 'demo-admin', 'password': 'public-demo-password', 'role': Role.ADMIN,
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_attempts_are_rate_limited_by_a_hashed_ip(self):
        for _ in range(10):
            response = self.client.post(reverse('accounts:login'), {
                'username': 'nobody', 'password': 'wrong-password', 'role': Role.MEMBER,
            })
            self.assertEqual(response.status_code, 200)
        self.assertEqual(RateLimitAttempt.objects.filter(scope='login').count(), 10)
        blocked = self.client.post(reverse('accounts:login'), {
            'username': 'nobody', 'password': 'wrong-password', 'role': Role.MEMBER,
        })
        self.assertContains(blocked, 'Too many sign-in attempts', status_code=200)
        self.assertEqual(RateLimitAttempt.objects.filter(scope='login').count(), 10)

    def test_public_signup_ignores_privileged_posted_role(self):
        response = self.client.post(reverse('accounts:signup'), {
            'username': 'newuser',
            'first_name': 'New',
            'last_name': 'User',
            'email': 'new@example.com',
            'role': Role.ADMIN,
            'password1': 'A-Strong-Passphrase-531!',
            'password2': 'A-Strong-Passphrase-531!',
            'accept_legal': 'on',
        })

        self.assertRedirects(response, reverse('dashboard:home'))
        user = User.objects.get(username='newuser')
        self.assertEqual(user.role, Role.MEMBER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_public_signup_form_does_not_expose_role_field(self):
        response = self.client.get(reverse('accounts:signup'))
        self.assertNotContains(response, '<label class="form-label">Role</label>', html=False)
        self.assertNotContains(response, 'name="role"', html=False)

    def test_member_cannot_open_admin_user_management(self):
        member = create_user('member', password='safe-password', role=Role.MEMBER)
        self.client.force_login(member)

        response = self.client.get(reverse('accounts:user_list'))

        self.assertRedirects(response, reverse('dashboard:home'))

    def test_member_cannot_change_another_users_role(self):
        member = create_user('member', password='safe-password', role=Role.MEMBER)
        target = create_user('target', password='safe-password', role=Role.MEMBER)
        self.client.force_login(member)

        response = self.client.post(reverse('accounts:user_edit', args=[target.pk]), {
            'first_name': 'Target', 'last_name': 'User', 'email': 'target@example.com',
            'role': Role.ADMIN, 'job_title': '', 'phone': '', 'is_active': 'on',
        })

        self.assertRedirects(response, reverse('dashboard:home'))
        target.refresh_from_db()
        self.assertEqual(target.role, Role.MEMBER)

    def test_admin_can_assign_privileged_role(self):
        admin = create_user('admin', password='safe-password', role=Role.ADMIN)
        target = create_user('target', password='safe-password', role=Role.MEMBER)
        self.client.force_login(admin)

        response = self.client.post(reverse('accounts:user_edit', args=[target.pk]), {
            'first_name': 'Target', 'last_name': 'User', 'email': 'target@example.com',
            'role': Role.MANAGER, 'job_title': '', 'phone': '', 'is_active': 'on',
        })

        self.assertRedirects(response, reverse('accounts:user_list'))
        target.refresh_from_db()
        self.assertEqual(target.role, Role.MANAGER)

    def test_profile_post_only_changes_logged_in_users_profile(self):
        user = create_user('member', password='safe-password', role=Role.MEMBER)
        other = create_user('other', password='safe-password', role=Role.MEMBER)
        self.client.force_login(user)

        response = self.client.post(reverse('accounts:profile'), {
            'first_name': 'Changed', 'last_name': 'Name', 'email': 'member@example.com',
            'job_title': '', 'phone': '', 'bio': '', 'color': '',
        })

        self.assertRedirects(response, reverse('accounts:profile'))
        user.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(user.first_name, 'Changed')
        self.assertEqual(other.first_name, '')

    def test_user_management_requires_authentication(self):
        response = self.client.get(reverse('accounts:user_list'))
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={reverse("accounts:user_list")}')

    def test_public_landing_page_does_not_query_or_expose_workspace_counts(self):
        response = self.client.get(reverse('accounts:home'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('stats', response.context)
        self.assertContains(response, '4')

    @override_settings(DEBUG=True)
    def test_demo_seed_is_idempotent_and_reset_preserves_non_demo_data(self):
        owner = create_user('project-owner', password='safe-password', role=Role.MANAGER)
        project = Project.objects.create(name='Customer work', key='CUST', owner=owner)
        task = Task.objects.create(title='Keep this task', project=project, reporter=owner)

        call_command('seed_demo', verbosity=0)
        first_demo_count = Task.objects.filter(is_demo=True).count()
        self.assertGreater(first_demo_count, 0)
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

        call_command('seed_demo', verbosity=0)
        self.assertEqual(Task.objects.filter(is_demo=True).count(), first_demo_count)

        call_command('seed_demo', reset=True, verbosity=0)
        self.assertEqual(User.objects.filter(is_demo=True).count(), 8)
        self.assertEqual(Project.objects.filter(is_demo=True).count(), 5)
        self.assertEqual(Task.objects.filter(is_demo=True).count(), first_demo_count)
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())
