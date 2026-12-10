from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.shortcuts import redirect
from django.utils import timezone

from .forms import LEGAL_POLICY_VERSION


class PrivateResponseMiddleware:
    """Prevent shared/browser caches from retaining signed-in workspace pages."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated and not request.path.startswith('/static/'):
            response['Cache-Control'] = 'private, no-store, max-age=0'
            response['Pragma'] = 'no-cache'
            response['Expires'] = '0'
        return response


class LegalAcceptanceMiddleware:
    """Require signed-in users to accept current terms before using the app."""

    ALLOWED_PATHS = {
        '/',
        '/about/',
        '/login/',
        '/logout/',
        '/privacy/',
        '/terms/',
        '/cookies/',
        '/refunds/',
        '/privacy/request/',
        '/terms/accept/',
        '/password/forgot/',
        '/account/set-password/',
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.user.is_authenticated
            and request.path not in self.ALLOWED_PATHS
            and not request.path.startswith(('/static/', '/media/'))
            and (
                not request.user.legal_acceptance_at
                or request.user.legal_acceptance_version != LEGAL_POLICY_VERSION
            )
        ):
            return redirect('accounts:accept_policies')
        return self.get_response(request)


class PermissionsPolicyMiddleware:
    """Apply a restrictive browser feature and content security policy."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        response['Content-Security-Policy'] = (
            "default-src 'self'; "
            "base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://www.googletagmanager.com; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
            "font-src 'self' data: https://cdnjs.cloudflare.com https://fonts.gstatic.com; "
            "img-src 'self' data: blob:; "
            "worker-src 'self'; manifest-src 'self'; "
            "connect-src 'self' https://www.google-analytics.com https://region1.google-analytics.com"
        )
        response['Cross-Origin-Resource-Policy'] = 'same-origin'
        return response


class WorkspaceTimezoneMiddleware:
    """Show dates and compute "today", overdue and due-soon in the workspace's timezone.

    Organization.timezone is chosen at sign-up; without this every date was
    UTC, so e.g. a task due today in India showed as overdue at 00:00-05:30.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        zone = None
        if request.user.is_authenticated:
            zone = workspace_zone(getattr(request.user.organization, 'timezone', ''))
        if zone:
            timezone.activate(zone)
        else:
            timezone.deactivate()
        try:
            return self.get_response(request)
        finally:
            timezone.deactivate()


@lru_cache(maxsize=64)
def workspace_zone(name):
    try:
        return ZoneInfo(name) if name else None
    except (ZoneInfoNotFoundError, ValueError):
        return None
