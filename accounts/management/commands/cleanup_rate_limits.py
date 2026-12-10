from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts import ratelimit
from accounts.models import PendingWorkspaceSignup


class Command(BaseCommand):
    help = 'Delete expired rate-limit records and expired workspace sign-up drafts.'

    def handle(self, *args, **options):
        attempts = ratelimit.cleanup()
        drafts = PendingWorkspaceSignup.objects.filter(expires_at__lte=timezone.now()).delete()[0]
        self.stdout.write(f'Removed {attempts} rate-limit records and {drafts} expired sign-up drafts.')
