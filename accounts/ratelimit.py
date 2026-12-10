"""IP-scoped request limits stored as one-way digests, never raw IPs."""
import random
from datetime import timedelta

from django.conf import settings
from django.core.signing import salted_hmac
from django.utils import timezone

from .models import RateLimitAttempt

RETENTION = timedelta(hours=1)
# Expired rows are pruned on roughly this share of writes instead of every
# request; `manage.py cleanup_rate_limits` can also run on a schedule.
CLEANUP_PROBABILITY = 0.02


def client_ip(request):
    """The client address, read from the trusted proxy header when configured.

    Behind a proxy such as Vercel, REMOTE_ADDR is the proxy, so every visitor
    would share one rate-limit bucket. Only trust a header the proxy itself
    overwrites (set DJANGO_CLIENT_IP_HEADER), never one clients can spoof.
    """
    header = settings.CLIENT_IP_HEADER
    if header:
        value = request.META.get(header, '')
        # X-Forwarded-For style headers list the original client first.
        ip = value.split(',', 1)[0].strip()
        if ip:
            return ip
    return request.META.get('REMOTE_ADDR', '') or 'unknown'


def digest(request, scope):
    return salted_hmac(f'rate-limit-{scope}', client_ip(request),
                       secret=settings.SECRET_KEY, algorithm='sha256').hexdigest()


def recent_count(request, scope, window):
    return RateLimitAttempt.objects.filter(
        scope=scope, ip_digest=digest(request, scope),
        created_at__gte=timezone.now() - window,
    ).count()


def record(request, scope):
    RateLimitAttempt.objects.create(scope=scope, ip_digest=digest(request, scope))
    if random.random() < CLEANUP_PROBABILITY:
        cleanup()


def clear(request, scope):
    RateLimitAttempt.objects.filter(scope=scope, ip_digest=digest(request, scope)).delete()


def hit(request, scope, *, limit, window):
    """Record one request; return False (without recording) once over limit."""
    if recent_count(request, scope, window) >= limit:
        return False
    record(request, scope)
    return True


def cleanup():
    return RateLimitAttempt.objects.filter(
        created_at__lt=timezone.now() - RETENTION,
    ).delete()[0]
