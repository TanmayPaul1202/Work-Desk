import base64
import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import ratelimit, supabase_auth
from .forms import LEGAL_POLICY_VERSION
from .models import Organization, RateLimitAttempt, Role, User

SUPABASE = {
    'SUPABASE_URL': 'https://project.supabase.example',
    'SUPABASE_ANON_KEY': 'anon-key',
    'PUBLIC_BASE_URL': 'https://workdesk.example',
}
AUTH_ID = '11111111-2222-3333-4444-555555555555'
STRONG = 'A-Strong-Passphrase-531!'


def make_token(*methods):
    def part(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip('=')
    claims = {'sub': AUTH_ID, 'amr': [{'method': m, 'timestamp': 1} for m in methods]}
    return f'{part({"alg": "HS256"})}.{part(claims)}.signature'


def create_user(username, **kwargs):
    kwargs.setdefault('organization', Organization.objects.get_or_create(name='Workspace')[0])
    kwargs.setdefault('legal_acceptance_at', timezone.now())
    kwargs.setdefault('legal_acceptance_version', LEGAL_POLICY_VERSION)
    return User.objects.create_user(username, **kwargs)


def provider_user(email, confirmed=True):
    return {'id': AUTH_ID, 'email': email,
            'email_confirmed_at': '2026-01-01T00:00:00Z' if confirmed else None}


@override_settings(**SUPABASE)
class SetPasswordTests(TestCase):
    def post(self, token, password=STRONG, confirm=None):
        return self.client.post(reverse('accounts:set_password'), {
            'access_token': token, 'password1': password, 'password2': confirm or password,
        })

    def test_page_renders_without_token(self):
        response = self.client.get(reverse('accounts:set_password'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Set your password')

    @patch('accounts.views.supabase_auth.update_password')
    @patch('accounts.views.supabase_auth.get_user')
    def test_invited_account_is_linked_and_signed_in(self, get_user, update_password):
        user = create_user('invitee', email='invitee@example.com', password='legacy-password')
        get_user.return_value = provider_user('Invitee@example.com')
        token = make_token('magiclink')

        response = self.post(token)

        self.assertRedirects(response, reverse('dashboard:home'))
        update_password.assert_called_once_with(token, STRONG)
        user.refresh_from_db()
        self.assertEqual(str(user.supabase_auth_id), AUTH_ID)
        self.assertFalse(user.has_usable_password())  # legacy password retired
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

    @patch('accounts.views.supabase_auth.update_password')
    @patch('accounts.views.supabase_auth.get_user')
    def test_password_signup_session_cannot_claim_an_account(self, get_user, update_password):
        # With email auto-confirm on, anyone could sign up with a victim's
        # address and get a "confirmed" session via password; reject it.
        user = create_user('victim', email='victim@example.com')
        get_user.return_value = provider_user('victim@example.com')

        response = self.post(make_token('password'))

        self.assertEqual(response.status_code, 400)
        update_password.assert_not_called()
        user.refresh_from_db()
        self.assertIsNone(user.supabase_auth_id)

    @patch('accounts.views.supabase_auth.update_password')
    @patch('accounts.views.supabase_auth.get_user')
    def test_unconfirmed_email_is_rejected(self, get_user, update_password):
        create_user('pending', email='pending@example.com')
        get_user.return_value = provider_user('pending@example.com', confirmed=False)
        self.assertEqual(self.post(make_token('otp')).status_code, 400)
        update_password.assert_not_called()

    @patch('accounts.views.supabase_auth.update_password')
    @patch('accounts.views.supabase_auth.get_user')
    def test_unknown_inactive_and_demo_accounts_are_rejected(self, get_user, update_password):
        create_user('gone', email='gone@example.com', is_active=False)
        create_user('demo', email='demo@example.com', is_demo=True)
        for email in ('nobody@example.com', 'gone@example.com', 'demo@example.com'):
            get_user.return_value = provider_user(email)
            self.assertEqual(self.post(make_token('recovery')).status_code, 404, email)
        update_password.assert_not_called()

    @patch('accounts.views.supabase_auth.update_password')
    @patch('accounts.views.supabase_auth.get_user')
    def test_linked_account_can_reset_password(self, get_user, update_password):
        user = create_user('linked', email='linked@example.com', supabase_auth_id=AUTH_ID)
        get_user.return_value = provider_user('linked@example.com')
        response = self.post(make_token('recovery'))
        self.assertRedirects(response, reverse('dashboard:home'))
        update_password.assert_called_once()
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

    @patch('accounts.views.supabase_auth.update_password')
    @patch('accounts.views.supabase_auth.get_user')
    def test_mismatched_or_weak_passwords_keep_the_token(self, get_user, update_password):
        create_user('weak', email='weak@example.com')
        get_user.return_value = provider_user('weak@example.com')
        token = make_token('magiclink')

        mismatch = self.post(token, STRONG, 'Different-Passphrase-99!')
        self.assertContains(mismatch, 'The passwords do not match.')
        self.assertContains(mismatch, f'value="{token}"')
        weak = self.post(token, 'password')
        self.assertEqual(weak.status_code, 200)
        update_password.assert_not_called()

    @patch('accounts.views.supabase_auth.get_user')
    def test_invalid_token_shows_link_error(self, get_user):
        get_user.side_effect = supabase_auth.SupabaseAuthError('bad token')
        response = self.post(make_token('magiclink'))
        self.assertContains(response, 'invalid or has expired', status_code=400)


@override_settings(**SUPABASE)
class PasswordEmailTests(TestCase):
    @patch('accounts.invitations.supabase_auth.send_password_recovery')
    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_forgot_password_sends_right_email_and_never_reveals_accounts(self, magic, recovery):
        create_user('legacy', email='legacy@example.com', password='legacy-password')
        create_user('linked', email='linked@example.com', supabase_auth_id=AUTH_ID)
        url = reverse('accounts:forgot_password')

        pages = [self.client.post(url, {'email': email}) for email in
                 ('legacy@example.com', 'linked@example.com', 'nobody@example.com')]

        redirect_to = 'https://workdesk.example/account/set-password/'
        magic.assert_called_once_with('legacy@example.com', redirect_to=redirect_to, create_user=True)
        recovery.assert_called_once_with('linked@example.com', redirect_to=redirect_to)
        for page in pages:
            self.assertContains(page, 'If an account exists for')

    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_forgot_password_is_rate_limited(self, magic):
        url = reverse('accounts:forgot_password')
        for _ in range(5):
            self.client.post(url, {'email': 'x@example.com'})
        self.assertEqual(self.client.post(url, {'email': 'x@example.com'}).status_code, 429)

    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_admin_can_resend_invitation_within_their_workspace_only(self, magic):
        admin = create_user('admin', role=Role.ADMIN, email='admin@example.com')
        invitee = create_user('invitee', email='invitee@example.com')
        outsider = create_user('outsider', email='out@example.com',
                               organization=Organization.objects.create(name='Other'))
        self.client.force_login(admin)

        response = self.client.post(reverse('accounts:user_send_password_email', args=[invitee.pk]))
        self.assertRedirects(response, reverse('accounts:user_list'))
        magic.assert_called_once()
        other = self.client.post(reverse('accounts:user_send_password_email', args=[outsider.pk]))
        self.assertEqual(other.status_code, 404)

        user_list = self.client.get(reverse('accounts:user_list'))
        self.assertContains(user_list, 'Invite pending')

    def test_member_cannot_send_password_emails_for_others(self):
        member = create_user('member', email='member@example.com')
        target = create_user('target', email='target@example.com')
        self.client.force_login(member)
        response = self.client.post(reverse('accounts:user_send_password_email', args=[target.pk]))
        self.assertRedirects(response, reverse('dashboard:home'))

    @patch('accounts.invitations.supabase_auth.send_password_recovery')
    def test_profile_change_password_emails_the_signed_in_user(self, recovery):
        user = create_user('linked', email='linked@example.com', supabase_auth_id=AUTH_ID)
        self.client.force_login(user)
        response = self.client.post(reverse('accounts:profile_password_email'))
        self.assertRedirects(response, reverse('accounts:profile'))
        recovery.assert_called_once()

    @override_settings(SUPABASE_URL='', SUPABASE_ANON_KEY='')
    def test_forgot_password_reports_missing_configuration(self):
        response = self.client.post(reverse('accounts:forgot_password'), {'email': 'a@example.com'})
        self.assertEqual(response.status_code, 503)

    @patch('accounts.invitations.supabase_auth.send_magic_link')
    def test_invite_command_targets_only_unlinked_active_real_accounts(self, magic):
        create_user('legacy', email='legacy@example.com')
        create_user('linked', email='linked@example.com', supabase_auth_id=AUTH_ID)
        create_user('inactive', email='inactive@example.com', is_active=False)
        create_user('demo', email='demo@example.com', is_demo=True)
        create_user('no-email', email='')
        out = StringIO()
        call_command('invite_unlinked_users', '--delay', '0', stdout=out)
        magic.assert_called_once_with(
            'legacy@example.com',
            redirect_to='https://workdesk.example/account/set-password/',
            create_user=True,
        )
        self.assertIn('Sent 1, failed 0.', out.getvalue())


class SessionMethodTests(TestCase):
    def test_reads_amr_methods_and_tolerates_garbage(self):
        self.assertEqual(supabase_auth.session_methods(make_token('otp', 'password')),
                         {'otp', 'password'})
        self.assertEqual(supabase_auth.session_methods('not-a-jwt'), set())
        self.assertEqual(supabase_auth.session_methods('a.@@@.c'), set())


class ClientIpAndRateLimitTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_uses_remote_addr_without_a_trusted_header(self):
        request = self.factory.get('/', REMOTE_ADDR='10.0.0.1', HTTP_X_REAL_IP='6.6.6.6')
        with override_settings(CLIENT_IP_HEADER=''):
            self.assertEqual(ratelimit.client_ip(request), '10.0.0.1')

    def test_uses_configured_proxy_header(self):
        request = self.factory.get('/', REMOTE_ADDR='10.0.0.1',
                                   HTTP_X_FORWARDED_FOR='203.0.113.5, 10.0.0.1')
        with override_settings(CLIENT_IP_HEADER='HTTP_X_FORWARDED_FOR'):
            self.assertEqual(ratelimit.client_ip(request), '203.0.113.5')

    @override_settings(CLIENT_IP_HEADER='HTTP_X_REAL_IP')
    def test_visitors_behind_one_proxy_get_separate_limits(self):
        first = self.factory.post('/', REMOTE_ADDR='10.0.0.1', HTTP_X_REAL_IP='198.51.100.1')
        second = self.factory.post('/', REMOTE_ADDR='10.0.0.1', HTTP_X_REAL_IP='198.51.100.2')
        for _ in range(2):
            self.assertTrue(ratelimit.hit(first, 'test', limit=2, window=timedelta(minutes=5)))
        self.assertFalse(ratelimit.hit(first, 'test', limit=2, window=timedelta(minutes=5)))
        self.assertTrue(ratelimit.hit(second, 'test', limit=2, window=timedelta(minutes=5)))

    def test_cleanup_removes_only_expired_records(self):
        RateLimitAttempt.objects.create(scope='old', ip_digest='x',
                                        created_at=timezone.now() - timedelta(hours=2))
        RateLimitAttempt.objects.create(scope='new', ip_digest='y')
        out = StringIO()
        call_command('cleanup_rate_limits', stdout=out)
        self.assertEqual(list(RateLimitAttempt.objects.values_list('scope', flat=True)), ['new'])
