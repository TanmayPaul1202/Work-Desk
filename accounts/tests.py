import hashlib
from datetime import timedelta
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.core.management import call_command
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse
from io import BytesIO
from urllib.error import HTTPError

from tasks.models import Project, Task
from .models import Organization, PendingWorkspaceSignup, RateLimitAttempt, Role, User
from .forms import LEGAL_POLICY_VERSION
from . import supabase_auth
from django.utils import timezone


SUPABASE_TEST_SETTINGS = {
    'SUPABASE_URL': 'https://project.supabase.example',
    'SUPABASE_ANON_KEY': 'anon-key',
    'PUBLIC_BASE_URL': 'https://workdesk.example',
}


def create_user(*args, **kwargs):
    kwargs.setdefault(
        'organization',
        Organization.objects.get_or_create(name='Test workspace')[0],
    )
    kwargs.setdefault('legal_acceptance_at', timezone.now())
    kwargs.setdefault('legal_acceptance_version', LEGAL_POLICY_VERSION)
    return User.objects.create_user(*args, **kwargs)


class SupabaseAuthApiTests(SimpleTestCase):
    @override_settings(
        SUPABASE_URL='https://project.supabase.co',
        SUPABASE_ANON_KEY='publishable-anon-key',
    )
    def test_signup_request_uses_public_key_and_verification_redirect(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"id":"12345678-1234-5678-1234-567812345678"}'

        with patch('accounts.supabase_auth.urlopen', return_value=response) as urlopen:
            result = supabase_auth.sign_up(
                'owner@example.com',
                'password-only-to-supabase',
                redirect_to='https://workdesk.example/signup/verify/?draft=opaque',
                metadata={'first_name': 'Owner'},
            )

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header('Apikey'), 'publishable-anon-key')
        self.assertIn('redirect_to=', request.full_url)
        self.assertEqual(result['id'], '12345678-1234-5678-1234-567812345678')

    @override_settings(
        SUPABASE_URL='https://project.supabase.co',
        SUPABASE_ANON_KEY='publishable-anon-key',
    )
    def test_provider_error_details_are_not_returned_to_callers(self):
        error = HTTPError(
            'https://project.supabase.co/auth/v1/signup',
            500,
            'provider error',
            {},
            BytesIO(b'{"message":"internal provider detail"}'),
        )
        with patch('accounts.supabase_auth.urlopen', side_effect=error):
            with self.assertRaises(supabase_auth.SupabaseAuthError) as raised:
                supabase_auth.sign_up(
                    'owner@example.com',
                    'password-only-to-supabase',
                    redirect_to='https://workdesk.example/signup/verify/?draft=opaque',
                    metadata={},
                )
        self.assertNotIn('internal provider detail', str(raised.exception))


class AccountSecurityTests(TestCase):
    def test_privacy_request_route_is_rate_limited(self):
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
            organization=Organization.objects.get_or_create(name='Test workspace')[0],
        )
        response = self.client.post(reverse('accounts:login'), {
            'username': 'demo-admin', 'password': 'public-demo-password',
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_attempts_are_rate_limited_by_a_hashed_ip(self):
        for _ in range(10):
            response = self.client.post(reverse('accounts:login'), {
                'username': 'nobody', 'password': 'wrong-password',
            })
            self.assertEqual(response.status_code, 200)
        self.assertEqual(RateLimitAttempt.objects.filter(scope='login').count(), 10)
        blocked = self.client.post(reverse('accounts:login'), {
            'username': 'nobody', 'password': 'wrong-password',
        })
        self.assertContains(blocked, 'Too many sign-in attempts', status_code=200)
        self.assertEqual(RateLimitAttempt.objects.filter(scope='login').count(), 10)

    @override_settings(PUBLIC_BASE_URL='https://workdesk.example')
    def test_public_signup_creates_private_workspace_and_first_admin(self):
        signup_url = reverse('accounts:signup')
        self.assertEqual(self.client.get(signup_url).status_code, 200)

        organization_count = Organization.objects.count()
        workspace_response = self.client.post(signup_url, {
            'step': 'workspace',
            'organization_name': 'Public team',
            'organization_slug': '',
            'organization_type': Organization.OrganizationType.COMPANY,
            'team_size': Organization.TeamSize.SIZE_2_10,
            'industry': Organization.Industry.IT,
            'timezone': 'UTC',
        })
        self.assertEqual(workspace_response.status_code, 200)
        self.assertContains(workspace_response, 'Admin Account')
        self.assertEqual(Organization.objects.count(), organization_count)
        self.assertFalse(User.objects.exists())

        with patch('accounts.views.supabase_auth.sign_up') as supabase_signup:
            supabase_signup.return_value = {
                'id': '12345678-1234-5678-1234-567812345678',
            }
            response = self.client.post(signup_url, {
                'step': 'admin',
                'username': '',
                'first_name': 'Public',
                'last_name': 'User',
                'email': 'public@example.com',
                'job_title': 'Owner',
                'password1': 'A-Strong-Passphrase-531!',
                'password2': 'A-Strong-Passphrase-531!',
                'accept_legal': 'on',
            })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Verify your email')
        self.assertContains(response, 'Sign-up submitted successfully.')
        self.assertEqual(Organization.objects.count(), organization_count)
        self.assertFalse(User.objects.exists())
        supabase_signup.assert_called_once()
        self.assertEqual(
            supabase_signup.call_args.args,
            ('public@example.com', 'A-Strong-Passphrase-531!'),
        )
        self.assertEqual(
            supabase_signup.call_args.kwargs['metadata']['first_name'], 'Public',
        )
        pending = PendingWorkspaceSignup.objects.get()
        self.assertFalse(hasattr(pending, 'password'))
        verification_url = supabase_signup.call_args.kwargs['redirect_to']
        draft_token = parse_qs(urlparse(verification_url).query)['draft'][0]
        verification_path = reverse('accounts:verify_signup')

        with patch('accounts.views.supabase_auth.get_user') as get_user:
            get_user.return_value = {
                'id': '12345678-1234-5678-1234-567812345678',
                'email': 'public@example.com',
                'email_confirmed_at': '2026-01-01T00:00:00Z',
            }
            response = self.client.post(verification_path, {
                'draft': draft_token,
                'access_token': 'verified-access-token',
            })

        self.assertRedirects(
            response, reverse('dashboard:home'), fetch_redirect_response=False,
        )
        dashboard_response = self.client.get(reverse('dashboard:home'))
        self.assertContains(dashboard_response, 'Workspace created successfully.')
        user = User.objects.get(email='public@example.com')
        self.assertTrue(user.username)
        self.assertEqual(user.organization.name, 'Public team')
        self.assertEqual(user.organization.slug, 'public-team')
        self.assertEqual(user.organization.organization_type, Organization.OrganizationType.COMPANY)
        self.assertEqual(user.organization.team_size, Organization.TeamSize.SIZE_2_10)
        self.assertEqual(user.organization.industry, Organization.Industry.IT)
        self.assertEqual(user.organization.timezone, 'UTC')
        self.assertEqual(user.organization.plan, Organization.Plan.FREE_20)
        self.assertEqual(user.organization.seat_limit, 20)
        self.assertEqual(user.organization.seats_used, 1)
        self.assertEqual(user.role, Role.ADMIN)
        self.assertEqual(str(user.supabase_auth_id), '12345678-1234-5678-1234-567812345678')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))
        pending.refresh_from_db()
        self.assertIsNotNone(pending.consumed_at)
        repeat = self.client.post(verification_path, {
            'draft': draft_token,
            'access_token': 'verified-access-token',
        })
        self.assertEqual(repeat.status_code, 400)
        self.assertEqual(Organization.objects.count(), organization_count + 1)

    @override_settings(PUBLIC_BASE_URL='https://workdesk.example')
    def test_workspace_signup_requires_verified_matching_email(self):
        signup_url = reverse('accounts:signup')
        organization_count = Organization.objects.count()
        workspace_response = self.client.post(signup_url, {
            'step': 'workspace',
            'organization_name': 'Verify team',
            'organization_slug': 'verify-team',
            'organization_type': Organization.OrganizationType.STARTUP,
            'team_size': Organization.TeamSize.JUST_ME,
            'industry': '',
            'timezone': 'UTC',
        })
        self.assertContains(workspace_response, 'Admin Account')
        with patch('accounts.views.supabase_auth.sign_up') as supabase_signup:
            supabase_signup.return_value = {'id': '12345678-1234-5678-1234-567812345678'}
            response = self.client.post(signup_url, {
                'step': 'admin',
                'first_name': 'Verify',
                'last_name': 'User',
                'email': 'verify@example.com',
                'username': '',
                'job_title': '',
                'password1': 'A-Strong-Passphrase-531!',
                'password2': 'A-Strong-Passphrase-531!',
                'accept_legal': 'on',
            })
        self.assertContains(response, 'Verify your email')
        draft_token = parse_qs(urlparse(
            supabase_signup.call_args.kwargs['redirect_to'],
        ).query)['draft'][0]

        with patch('accounts.views.supabase_auth.get_user') as get_user:
            get_user.return_value = {
                'id': '12345678-1234-5678-1234-567812345678',
                'email': 'different@example.com',
                'email_confirmed_at': '2026-01-01T00:00:00Z',
            }
            response = self.client.post(reverse('accounts:verify_signup'), {
                'draft': draft_token,
                'access_token': 'verified-access-token',
            })

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'not verified', status_code=400)
        self.assertEqual(Organization.objects.count(), organization_count)
        self.assertFalse(User.objects.exists())

    def test_workspace_slug_availability_does_not_expose_workspace_data(self):
        Organization.objects.create(name='Existing private team', slug='existing-team')
        signup_token = 'private-pending-token'
        PendingWorkspaceSignup.objects.create(
            token_digest=hashlib.sha256(signup_token.encode()).hexdigest(),
            organization_name='Reserved workspace',
            organization_slug='reserved-team',
            organization_type=Organization.OrganizationType.COMPANY,
            team_size=Organization.TeamSize.JUST_ME,
            timezone='UTC',
            first_name='Pending',
            last_name='Owner',
            email='pending@example.com',
            legal_acceptance_version=LEGAL_POLICY_VERSION,
            expires_at=timezone.now() + timedelta(hours=1),
        )

        available = self.client.get(
            reverse('accounts:signup_slug_availability'), {'slug': 'new-team'},
        )
        unavailable = self.client.get(
            reverse('accounts:signup_slug_availability'), {'slug': 'existing-team'},
        )
        reserved = self.client.get(
            reverse('accounts:signup_slug_availability'), {'slug': 'reserved-team'},
        )

        self.assertEqual(available.json(), {'available': True})
        self.assertEqual(unavailable.json(), {'available': False})
        self.assertEqual(reserved.json(), {'available': False})
        self.assertNotContains(unavailable, 'Existing private team')

        session = self.client.session
        session['pending_workspace_signup_token'] = signup_token
        session.save()
        own_reservation = self.client.get(
            reverse('accounts:signup_slug_availability'), {'slug': 'reserved-team'},
        )
        self.assertEqual(own_reservation.json(), {'available': True})

    @override_settings(PUBLIC_BASE_URL='https://workdesk.example')
    def test_workspace_signup_retry_reuses_pending_verification_token(self):
        signup_url = reverse('accounts:signup')
        self.client.post(signup_url, {
            'step': 'workspace',
            'organization_name': 'Retry team',
            'organization_slug': 'retry-team',
            'organization_type': Organization.OrganizationType.COMPANY,
            'team_size': Organization.TeamSize.JUST_ME,
            'industry': '',
            'timezone': 'UTC',
        })
        admin_data = {
            'step': 'admin',
            'first_name': 'Retry',
            'last_name': 'Owner',
            'email': 'retry@example.com',
            'username': '',
            'job_title': '',
            'password1': 'A-Strong-Passphrase-531!',
            'password2': 'A-Strong-Passphrase-531!',
            'accept_legal': 'on',
        }
        with patch(
            'accounts.views.supabase_auth.sign_up',
            side_effect=[
                supabase_auth.SupabaseAuthError(
                    'Authentication is temporarily unavailable.',
                    retryable=True,
                ),
                {'id': '12345678-1234-5678-1234-567812345678'},
            ],
        ) as supabase_signup:
            first_response = self.client.post(signup_url, admin_data)
            self.assertEqual(first_response.status_code, 200)
            self.assertContains(first_response, 'temporarily unavailable')
            pending = PendingWorkspaceSignup.objects.get()
            first_draft = parse_qs(urlparse(
                supabase_signup.call_args.kwargs['redirect_to'],
            ).query)['draft'][0]

            second_response = self.client.post(signup_url, admin_data)

        self.assertEqual(second_response.status_code, 200)
        self.assertContains(second_response, 'Verify your email')
        self.assertEqual(PendingWorkspaceSignup.objects.count(), 1)
        second_draft = parse_qs(urlparse(
            supabase_signup.call_args.kwargs['redirect_to'],
        ).query)['draft'][0]
        self.assertEqual(first_draft, second_draft)
        pending.refresh_from_db()
        self.assertEqual(
            pending.token_digest,
            hashlib.sha256(first_draft.encode()).hexdigest(),
        )

    def test_supabase_account_can_sign_in_through_existing_django_session(self):
        auth_id = '12345678-1234-5678-1234-567812345678'
        user = create_user(
            'supabase-user',
            email='supabase@example.com',
            role=Role.ADMIN,
            supabase_auth_id=auth_id,
        )
        user.set_unusable_password()
        user.save(update_fields=['password'])

        with patch('accounts.views.supabase_auth.sign_in_with_password') as sign_in:
            sign_in.return_value = {
                'access_token': 'access-token',
                'user': {
                    'id': auth_id,
                    'email': 'supabase@example.com',
                    'email_confirmed_at': '2026-01-01T00:00:00Z',
                },
            }
            response = self.client.post(reverse('accounts:login'), {
                'username': 'supabase@example.com',
                'password': 'Supabase-password-123!',
            })

        self.assertRedirects(response, reverse('dashboard:home'))
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))
        sign_in.assert_called_once_with('supabase@example.com', 'Supabase-password-123!')

    def test_workspace_url_resolves_only_for_its_signed_in_organization(self):
        admin = create_user('workspace-url-admin', role=Role.ADMIN)
        other_workspace = Organization.objects.create(name='Other URL workspace')
        workspace_url = reverse(
            'accounts:workspace_entry', args=[admin.organization.slug],
        )

        anonymous_response = self.client.get(workspace_url)
        self.assertRedirects(
            anonymous_response,
            f'{reverse("accounts:login")}?next={workspace_url}',
            fetch_redirect_response=False,
        )
        self.client.force_login(admin)
        self.assertRedirects(
            self.client.get(workspace_url),
            reverse('dashboard:home'),
        )
        self.assertEqual(
            self.client.get(reverse(
                'accounts:workspace_entry', args=[other_workspace.slug],
            )).status_code,
            404,
        )

    def test_login_does_not_require_a_role_selection(self):
        user = create_user('manager-login', password='safe-password', role=Role.MANAGER)
        response = self.client.get(reverse('accounts:login'))
        self.assertNotContains(response, 'name="role"')

        response = self.client.post(reverse('accounts:login'), {
            'username': 'manager-login', 'password': 'safe-password',
        })
        self.assertRedirects(response, reverse('dashboard:home'))
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

    def test_member_cannot_open_admin_user_management(self):
        member = create_user('member', password='safe-password', role=Role.MEMBER)
        self.client.force_login(member)

        response = self.client.get(reverse('accounts:user_list'))

        self.assertRedirects(response, reverse('dashboard:home'))
        response = self.client.get(reverse('accounts:user_create'))
        self.assertRedirects(response, reverse('dashboard:home'))

    @override_settings(**SUPABASE_TEST_SETTINGS)
    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_manager_can_create_member_who_is_invited_by_email(self, send_link):
        manager = create_user('manager', password='safe-password', role=Role.MANAGER)
        self.client.force_login(manager)
        create_url = reverse('accounts:user_create')

        response = self.client.get(create_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="role"')
        self.assertNotContains(response, 'name="password1"')
        self.assertContains(response, 'Add a team member')

        response = self.client.post(create_url, {
            'username': 'new-member',
            'first_name': 'New',
            'last_name': 'Member',
            'email': 'new-member@example.com',
            'job_title': '',
            'role': Role.ADMIN,
        })
        self.assertRedirects(response, reverse('dashboard:home'))
        member = User.objects.get(username='new-member')
        self.assertEqual(member.role, Role.MEMBER)
        self.assertEqual(member.organization_id, manager.organization_id)
        self.assertFalse(member.has_usable_password())
        self.assertIsNone(member.supabase_auth_id)
        self.assertFalse(member.is_staff)
        self.assertFalse(member.is_superuser)
        send_link.assert_called_once_with(
            'new-member@example.com',
            redirect_to='https://workdesk.example/account/set-password/',
            create_user=True,
        )

    @override_settings(**SUPABASE_TEST_SETTINGS)
    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_admin_can_create_account_with_selected_role(self, send_link):
        admin = create_user('admin', password='safe-password', role=Role.ADMIN)
        self.client.force_login(admin)
        create_url = reverse('accounts:user_create')
        response = self.client.get(create_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="role"')

        response = self.client.post(create_url, {
            'username': 'new-manager',
            'first_name': 'New',
            'last_name': 'Manager',
            'email': 'new-manager@example.com',
            'role': Role.MANAGER,
            'job_title': '',
        })

        self.assertRedirects(response, reverse('accounts:user_list'))
        manager = User.objects.get(username='new-manager')
        self.assertEqual(manager.role, Role.MANAGER)
        self.assertEqual(manager.organization_id, admin.organization_id)
        self.assertFalse(manager.has_usable_password())
        send_link.assert_called_once()

    def test_account_creation_is_refused_when_invitations_are_not_configured(self):
        admin = create_user('admin', password='safe-password', role=Role.ADMIN)
        self.client.force_login(admin)
        response = self.client.post(reverse('accounts:user_create'), {
            'username': 'nobody', 'first_name': 'No', 'last_name': 'Body',
            'email': 'nobody@example.com', 'role': Role.MEMBER, 'job_title': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Account emails are not configured yet')
        self.assertFalse(User.objects.filter(username='nobody').exists())

    @override_settings(**SUPABASE_TEST_SETTINGS)
    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_account_is_kept_with_warning_when_invitation_email_fails(self, send_link):
        send_link.side_effect = supabase_auth.SupabaseAuthError('Too many requests were sent.')
        admin = create_user('admin', password='safe-password', role=Role.ADMIN)
        self.client.force_login(admin)
        response = self.client.post(reverse('accounts:user_create'), {
            'username': 'late-invite', 'first_name': 'Late', 'last_name': 'Invite',
            'email': 'late@example.com', 'role': Role.MEMBER, 'job_title': '',
        }, follow=True)
        self.assertTrue(User.objects.filter(username='late-invite').exists())
        self.assertContains(response, 'could not be sent')

    def test_workspace_admin_cannot_list_or_edit_another_workspaces_users(self):
        admin = create_user('workspace-admin', password='safe-password', role=Role.ADMIN)
        other_workspace = Organization.objects.create(name='Other workspace')
        other_user = create_user(
            'other-workspace-user', password='safe-password', role=Role.MEMBER,
            organization=other_workspace,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('accounts:user_list'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'other-workspace-user')
        self.assertEqual(
            self.client.get(reverse('accounts:user_edit', args=[other_user.pk])).status_code,
            404,
        )

    @override_settings(**SUPABASE_TEST_SETTINGS)
    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_free_plan_allows_twenty_accounts_and_blocks_the_next_one(self, send_link):
        admin = create_user('seat-admin', password='safe-password', role=Role.ADMIN)
        for index in range(18):
            create_user(
                f'seat-user-{index}', password='safe-password', role=Role.MEMBER,
            )
        self.client.force_login(admin)
        dashboard = self.client.get(reverse('dashboard:home'))
        self.assertContains(dashboard, 'Free (20 seats)')
        self.assertContains(dashboard, '19 / 20')

        response = self.client.post(reverse('accounts:user_create'), {
            'username': 'twentieth-user',
            'first_name': 'Last',
            'last_name': 'Seat',
            'email': 'twentieth@example.com',
            'role': Role.MEMBER,
            'job_title': '',
        })
        self.assertRedirects(response, reverse('accounts:user_list'))
        self.assertEqual(admin.organization.users.count(), 20)
        user_list = self.client.get(reverse('accounts:user_list'))
        self.assertContains(user_list, 'Seat limit reached')

        response = self.client.post(reverse('accounts:user_create'), {
            'username': 'twenty-first-user',
            'first_name': 'Over',
            'last_name': 'Limit',
            'email': 'twenty-first@example.com',
            'role': Role.MEMBER,
            'job_title': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Free (20 seats) limit of 20 accounts')
        self.assertFalse(User.objects.filter(username='twenty-first-user').exists())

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
        project = Project.objects.create(
            name='Customer work', key='CUST', owner=owner,
            organization=owner.organization,
        )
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


class PolicyAndEmailRegressionTests(TestCase):
    def test_outdated_policy_acceptance_shows_form_instead_of_redirect_loop(self):
        user = create_user(
            'old-policy', password='safe-password',
            legal_acceptance_version='2000-01-01',
        )
        self.client.force_login(user)
        dashboard = self.client.get(reverse('dashboard:home'))
        self.assertRedirects(dashboard, reverse('accounts:accept_policies'))
        page = self.client.get(reverse('accounts:accept_policies'))
        self.assertEqual(page.status_code, 200)

        accepted = self.client.post(reverse('accounts:accept_policies'), {'accept_legal': 'on'})
        self.assertRedirects(accepted, reverse('dashboard:home'), fetch_redirect_response=False)
        user.refresh_from_db()
        self.assertEqual(user.legal_acceptance_version, LEGAL_POLICY_VERSION)

    def _profile_post(self, email):
        return self.client.post(reverse('accounts:profile'), {
            'first_name': 'Pat', 'last_name': 'Lee', 'email': email,
            'job_title': '', 'phone': '', 'bio': '', 'color': '',
        })

    def test_profile_rejects_email_used_by_another_account(self):
        create_user('taken', email='taken@example.com')
        user = create_user('pat', email='pat@example.com', password='safe-password')
        self.client.force_login(user)
        response = self._profile_post('TAKEN@example.com')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Another account already uses this email.')
        user.refresh_from_db()
        self.assertEqual(user.email, 'pat@example.com')

    def test_supabase_linked_email_cannot_be_changed(self):
        user = create_user(
            'linked', email='linked@example.com',
            supabase_auth_id='12345678-1234-5678-1234-567812345678',
        )
        self.client.force_login(user)
        response = self._profile_post('changed@example.com')
        self.assertRedirects(response, reverse('accounts:profile'))
        user.refresh_from_db()
        self.assertEqual(user.email, 'linked@example.com')

    def test_database_rejects_case_insensitive_duplicate_email(self):
        from django.db import IntegrityError, transaction
        create_user('first', email='dup@example.com')
        with self.assertRaises(IntegrityError), transaction.atomic():
            create_user('second', email='DUP@example.com')
        create_user('blank-one', email='')
        create_user('blank-two', email='')  # blank emails stay allowed

    @override_settings(CONTACT_EMAIL='privacy@example.com',
                       EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_signed_out_privacy_request_is_forwarded_to_contact_email(self):
        from django.core import mail
        response = self.client.post(reverse('accounts:privacy_request'), {
            'name': 'Visitor', 'email': 'visitor@example.com', 'kind': 'ACCESS',
            'details': 'Please send me a copy of my data.', 'consent': 'on',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['privacy@example.com'])
        self.assertEqual(mail.outbox[0].reply_to, ['visitor@example.com'])
