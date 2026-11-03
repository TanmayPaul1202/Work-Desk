from django.conf import settings
from .models import DEFAULT_THEME


def theme_context(request):
    """Expose the active theme (based on the logged-in user's role) to all templates."""
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        theme = user.theme
    else:
        theme = DEFAULT_THEME
    return {'theme': theme}


def seo_context(request):
    base_url = settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')
    return {
        'public_base_url': base_url,
        'canonical_url': f"{base_url}{request.path}",
        'google_site_verification': settings.GOOGLE_SITE_VERIFICATION,
        'ga4_measurement_id': settings.GA4_MEASUREMENT_ID,
        'supabase_dashboard_url': getattr(settings, 'SUPABASE_DASHBOARD_URL', ''),
        'google_play_store_url': settings.GOOGLE_PLAY_STORE_URL,
        'apple_app_store_url': settings.APPLE_APP_STORE_URL,
    }
