"""Sending Supabase sign-in emails for WorkDesk accounts.

Every account signs in through Supabase Auth. People added by an
administrator or manager (and legacy accounts that still have a Django
password) get a one-time link to choose a password; linked accounts that
forgot theirs get Supabase's password-recovery email. Both links open
accounts:set_password.
"""
from django.conf import settings
from django.urls import reverse

from . import supabase_auth


class InvitationError(Exception):
    def __init__(self, public_message):
        super().__init__(public_message)
        self.public_message = public_message


def public_origin(request):
    """The origin Supabase links should return to.

    Production must use the configured canonical origin: a Host-header derived
    URL could send someone's sign-in link to another site.
    """
    if settings.PUBLIC_BASE_URL:
        return settings.PUBLIC_BASE_URL
    if settings.DEBUG:
        return request.build_absolute_uri('/').rstrip('/')
    return None


def set_password_url(request):
    origin = public_origin(request)
    return f'{origin}{reverse("accounts:set_password")}' if origin else None


def ensure_configured(request):
    """Raise InvitationError if sign-in emails cannot be sent at all."""
    if not (settings.SUPABASE_URL and settings.SUPABASE_ANON_KEY) or not set_password_url(request):
        raise InvitationError(
            'Account emails are not configured yet (Supabase Auth and the public site URL). '
            'Ask the site operator to finish setup.'
        )


def send_account_email(request, user):
    """Send the right password email for `user`; raise InvitationError on failure."""
    ensure_configured(request)
    send_account_email_to(user, redirect_to=set_password_url(request))


def send_account_email_to(user, *, redirect_to):
    try:
        if user.supabase_auth_id:
            supabase_auth.send_password_recovery(user.email, redirect_to=redirect_to)
        else:
            supabase_auth.send_magic_link(user.email, redirect_to=redirect_to, create_user=True)
    except supabase_auth.SupabaseAuthError as error:
        raise InvitationError(error.public_message) from None


def is_invitable(user):
    return bool(user.is_active and user.email and not user.is_demo)
