from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.core import mail
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            href = dict(attrs).get('href')
            if href:
                self.hrefs.append(href)


class HealthCheckTests(TestCase):
    def test_health_check_reports_database_readiness(self):
        response = self.client.get(reverse('healthz'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_health_check_hides_database_error_details(self):
        with patch('config.views.connection.cursor', side_effect=DatabaseError('private connection details')):
            response = self.client.get(reverse('healthz'))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'unavailable'})
        self.assertNotIn(b'private connection details', response.content)


class PublicSiteTests(TestCase):
    public_pages = (
        ('accounts:home', 'WorkDesk — Project work, made clear'),
        ('accounts:about', 'About WorkDesk'),
        ('accounts:contact', 'Contact WorkDesk'),
        ('accounts:privacy_policy', 'Privacy Policy — WorkDesk'),
        ('accounts:terms', 'Terms of Service — WorkDesk'),
        ('accounts:cookies_policy', 'Cookies Policy — WorkDesk'),
        ('accounts:refund_policy', 'Refund Policy — WorkDesk'),
    )

    def test_public_pages_have_unique_titles_descriptions_canonical_and_one_h1(self):
        titles = set()
        for route, expected_title in self.public_pages:
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                title = re.search(r'<title>(.*?)</title>', html, re.S).group(1).strip()
                description = re.search(r'<meta name="description" content="(.*?)">', html, re.S).group(1)
                self.assertEqual(title, expected_title)
                self.assertNotIn(title, titles)
                titles.add(title)
                self.assertGreater(len(description), 30)
                self.assertIn('<link rel="canonical"', html)
                self.assertEqual(len(re.findall(r'<h1(?:\s|>)', html)), 1)

    def test_public_page_internal_links_resolve(self):
        paths = {reverse(route) for route, _ in self.public_pages}
        internal_links = set()
        for path in paths:
            response = self.client.get(path)
            parser = LinkCollector()
            parser.feed(response.content.decode())
            for href in parser.hrefs:
                parsed = urlsplit(href)
                if not parsed.netloc and parsed.path.startswith('/') and not parsed.path.startswith('/static/'):
                    internal_links.add(parsed.path)
        for path in sorted(internal_links):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertIn(response.status_code, (200, 301, 302), f'Broken internal link: {path}')

    @override_settings(PUBLIC_BASE_URL='')
    def test_sitemap_and_robots_exclude_private_workspace(self):
        sitemap = self.client.get('/sitemap.xml')
        self.assertEqual(sitemap.status_code, 200)
        self.assertIn(b'/contact/', sitemap.content)
        self.assertNotIn(b'/app/', sitemap.content)
        robots = self.client.get('/robots.txt')
        self.assertEqual(robots.status_code, 200)
        self.assertIn(b'Disallow: /app/', robots.content)
        self.assertIn(b'Sitemap: http://testserver/sitemap.xml', robots.content)
        self.assertNotIn(b'/privacy/request/', robots.content)

    @override_settings(GA4_MEASUREMENT_ID='G-TEST12345', GOOGLE_SITE_VERIFICATION='verified-test-token')
    def test_google_integrations_are_configurable_and_analytics_is_consent_gated(self):
        response = self.client.get(reverse('accounts:home'))
        self.assertContains(response, 'google-site-verification" content="verified-test-token')
        self.assertContains(response, 'analytics-consent')
        self.assertContains(response, 'G-TEST12345')
        self.assertContains(response, 'Analytics settings')
        self.assertNotContains(response, '<script async src="https://www.googletagmanager.com', html=False)
        self.assertContains(response, 'if (window.workdeskAnalyticsLoaded) return;')

    def test_security_headers_are_present(self):
        response = self.client.get(reverse('accounts:home'))
        self.assertEqual(response['X-Frame-Options'], 'DENY')
        self.assertEqual(response['Referrer-Policy'], 'strict-origin-when-cross-origin')
        self.assertEqual(response['Permissions-Policy'], 'camera=(), microphone=(), geolocation=()')
        self.assertIn("frame-ancestors 'none'", response['Content-Security-Policy'])
        self.assertEqual(response['Cross-Origin-Resource-Policy'], 'same-origin')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'], PUBLIC_BASE_URL='https://workdesk.example')
    def test_missing_route_uses_custom_noindex_404(self):
        response = self.client.get('/missing-route/')
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'Page not found', status_code=404)
        self.assertContains(response, 'noindex', status_code=404)

    def test_existing_redirects_cover_legacy_admin_and_missing_trailing_slash(self):
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('dashboard:home'))
        response = self.client.get('/about')
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response['Location'], '/about/')

    def test_contact_form_validates_and_sends_through_configured_email_backend(self):
        with override_settings(CONTACT_EMAIL='contact@example.test', DEFAULT_FROM_EMAIL='workdesk@example.test', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.post(reverse('accounts:contact'), {
                'name': 'Test Person', 'email': 'person@example.test',
                'subject': 'Question', 'message': 'I have a question about WorkDesk.', 'website': '',
            })
            self.assertRedirects(response, reverse('accounts:contact'))
            self.assertEqual(len(mail.outbox), 1)
            self.assertEqual(mail.outbox[0].reply_to, ['person@example.test'])

    def test_contact_rate_limit_and_honeypot(self):
        data = {'name': 'Bot', 'email': 'bot@example.test', 'subject': 'Hi', 'message': 'A sufficiently long message.', 'website': ''}
        with override_settings(CONTACT_EMAIL='contact@example.test', DEFAULT_FROM_EMAIL='workdesk@example.test', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            for _ in range(3):
                self.client.post(reverse('accounts:contact'), data)
            limited = self.client.post(reverse('accounts:contact'), data)
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(len(mail.outbox), 3)

        self.client.cookies.clear()
        client = self.client
        from accounts.models import RateLimitAttempt
        RateLimitAttempt.objects.filter(scope='contact').delete()
        response = client.post(reverse('accounts:contact'), {**data, 'website': 'https://spam.example'})
        self.assertRedirects(response, reverse('accounts:contact'))
        self.assertEqual(len(mail.outbox), 3)

    def test_contact_validation_feedback_is_assistive_technology_friendly(self):
        response = self.client.post(reverse('accounts:contact'), {
            'name': 'Test Person', 'email': 'not-an-email',
            'subject': 'Question', 'message': 'A long enough message for this form.', 'website': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, 'aria-describedby="id_email-error"')

    def test_authenticated_workspace_pages_are_not_indexable_and_require_login(self):
        from accounts.models import Organization
        user = get_user_model().objects.create_user(
            username='seo-test', password='A-long-test-password-123!',
            organization=Organization.objects.create(name='SEO test workspace'),
        )
        from django.utils import timezone
        user.legal_acceptance_at = timezone.now()
        from accounts.forms import LEGAL_POLICY_VERSION
        user.legal_acceptance_version = LEGAL_POLICY_VERSION
        user.save(update_fields=['legal_acceptance_at', 'legal_acceptance_version'])
        response = self.client.get(reverse('dashboard:home'))
        self.assertEqual(response.status_code, 302)
        self.client.force_login(user)
        response = self.client.get(reverse('dashboard:home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'noindex, nofollow, noarchive')
        self.assertIn('no-store', response['Cache-Control'])
