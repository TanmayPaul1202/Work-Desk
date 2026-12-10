import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse

from accounts import invitations
from accounts.models import User


class Command(BaseCommand):
    help = (
        'Email every active account that has not moved to Supabase Auth yet '
        '(no linked Supabase user) a link to set its password. Their existing '
        'Django password keeps working until they do.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--workspace', help='Only this workspace slug.')
        parser.add_argument('--dry-run', action='store_true', help='List recipients without sending.')
        parser.add_argument('--base-url', help='Public origin for links (defaults to DJANGO_PUBLIC_BASE_URL).')
        parser.add_argument('--delay', type=float, default=1.0,
                            help='Seconds to wait between emails (Supabase rate-limits auth emails).')

    def handle(self, *args, **options):
        origin = (options['base_url'] or settings.PUBLIC_BASE_URL).rstrip('/')
        if not origin:
            raise CommandError('Set DJANGO_PUBLIC_BASE_URL or pass --base-url.')
        if not (settings.SUPABASE_URL and settings.SUPABASE_ANON_KEY) and not options['dry_run']:
            raise CommandError('SUPABASE_URL and SUPABASE_ANON_KEY must be configured.')
        redirect_to = f'{origin}{reverse("accounts:set_password")}'

        users = User.objects.filter(
            supabase_auth_id__isnull=True, is_active=True, is_demo=False,
        ).exclude(email='').select_related('organization').order_by('organization__slug', 'pk')
        if options['workspace']:
            users = users.filter(organization__slug=options['workspace'])

        sent = failed = 0
        for user in users:
            label = f'{user.organization.slug}: {user.username} <{user.email}>'
            if options['dry_run']:
                self.stdout.write(f'would invite {label}')
                continue
            try:
                invitations.send_account_email_to(user, redirect_to=redirect_to)
            except invitations.InvitationError as error:
                failed += 1
                self.stderr.write(f'FAILED {label}: {error.public_message}')
            else:
                sent += 1
                self.stdout.write(f'invited {label}')
            time.sleep(options['delay'])
        if not options['dry_run']:
            self.stdout.write(self.style.SUCCESS(f'Sent {sent}, failed {failed}.'))
