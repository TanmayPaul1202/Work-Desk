import base64
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings


class SupabaseAuthError(Exception):
    def __init__(self, public_message, *, retryable=False):
        super().__init__(public_message)
        self.public_message = public_message
        self.retryable = retryable


def _configured():
    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise SupabaseAuthError(
            'Workspace sign-up is temporarily unavailable. Please try again later.',
            retryable=True,
        )


def _request(path, *, method='GET', body=None, access_token=None, query=None):
    _configured()
    url = f'{settings.SUPABASE_URL}/auth/v1/{path}'
    if query:
        url = f'{url}?{urlencode(query)}'
    headers = {
        'apikey': settings.SUPABASE_ANON_KEY,
        'Accept': 'application/json',
    }
    if body is not None:
        headers['Content-Type'] = 'application/json'
    if access_token:
        headers['Authorization'] = f'Bearer {access_token}'
    payload = json.dumps(body).encode('utf-8') if body is not None else None
    request = Request(url, data=payload, headers=headers, method=method)

    try:
        with urlopen(request, timeout=10) as response:
            response_body = response.read()
    except HTTPError as error:
        response_body = error.read()
        try:
            provider_error = json.loads(response_body.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            provider_error = {}
        message = 'We could not complete authentication. Please try again.'
        provider_message = str(
            provider_error.get('msg')
            or provider_error.get('message')
            or provider_error.get('error_description')
            or ''
        ).lower()
        if error.code == 429:
            message = 'Too many requests were sent. Please wait a few minutes and try again.'
        elif 'should be different' in provider_message:
            message = 'Choose a password that is different from your current one.'
        elif error.code == 422 and path == 'user' and 'password' in provider_message:
            message = 'That password does not meet the security requirements. Choose a stronger one.'
        elif 'already registered' in provider_message or 'already exists' in provider_message:
            message = 'An account with this email already exists. Sign in instead.'
        elif 'not confirmed' in provider_message or 'not verified' in provider_message:
            message = 'Verify your email address before signing in.'
        elif path.startswith('token') and error.code in {400, 401}:
            message = 'The email or password is incorrect, or the email has not been verified.'
        raise SupabaseAuthError(
            message, retryable=error.code == 429 or error.code >= 500,
        ) from None
    except (TimeoutError, URLError):
        raise SupabaseAuthError(
            'Authentication is temporarily unavailable. Please try again.',
            retryable=True,
        ) from None

    if not response_body:
        return {}
    try:
        return json.loads(response_body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SupabaseAuthError(
            'The authentication service returned an invalid response. Please try again.',
            retryable=True,
        ) from None


def sign_up(email, password, *, redirect_to, metadata):
    return _request(
        'signup',
        method='POST',
        query={'redirect_to': redirect_to},
        body={'email': email, 'password': password, 'data': metadata},
    )


def sign_in_with_password(email, password):
    return _request(
        'token',
        method='POST',
        query={'grant_type': 'password'},
        body={'email': email, 'password': password},
    )


def get_user(access_token):
    return _request('user', access_token=access_token)


def send_magic_link(email, *, redirect_to, create_user=True):
    """Email a one-time sign-in link, creating the Supabase user if needed.

    Used to invite accounts created by an administrator: the link opens the
    set-password page with a session that proves the person owns the inbox.
    """
    return _request(
        'otp',
        method='POST',
        query={'redirect_to': redirect_to},
        body={'email': email, 'create_user': create_user},
    )


def send_password_recovery(email, *, redirect_to):
    return _request(
        'recover',
        method='POST',
        query={'redirect_to': redirect_to},
        body={'email': email},
    )


def update_password(access_token, password):
    return _request(
        'user',
        method='PUT',
        access_token=access_token,
        body={'password': password},
    )


# Sessions that can only be obtained by following a link sent to the inbox.
EMAIL_LINK_METHODS = frozenset({'email/signup', 'recovery', 'magiclink', 'invite', 'otp'})


def session_methods(access_token):
    """Authentication methods (JWT "amr") recorded in an access token.

    Read only after get_user() has accepted the token, which is what verifies
    its signature; this just decodes the payload.
    """
    try:
        payload = access_token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError, TypeError):
        return set()
    methods = set()
    for entry in claims.get('amr') or []:
        if isinstance(entry, dict) and isinstance(entry.get('method'), str):
            methods.add(entry['method'])
        elif isinstance(entry, str):
            methods.add(entry)
    return methods
