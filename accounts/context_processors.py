from .models import DEFAULT_THEME


def theme_context(request):
    """Expose the active theme (based on the logged-in user's role) to all templates."""
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        theme = user.theme
    else:
        theme = DEFAULT_THEME
    return {'theme': theme}
