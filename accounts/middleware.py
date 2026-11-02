from django.shortcuts import redirect

from .forms import LEGAL_POLICY_VERSION


class LegalAcceptanceMiddleware:
    """Require signed-in users to accept current terms before using the app."""

    ALLOWED_PATHS = {
        '/',
        '/about/',
        '/login/',
        '/logout/',
        '/signup/',
        '/privacy/',
        '/terms/',
        '/cookies/',
        '/refunds/',
        '/privacy/request/',
        '/terms/accept/',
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
    """Disable browser capabilities this application does not use."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        return response
