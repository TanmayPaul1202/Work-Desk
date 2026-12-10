"""
Django settings for the WorkDesk project.
"""

import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

import dj_database_url
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# Local development can use ignored .env and .env.local files. load_dotenv never
# overrides a variable that is already set, so precedence is: real environment
# variables (Vercel, Docker), then .env.local (personal overrides), then .env.
_HOST_ENV_NAMES = frozenset(os.environ)  # set by the shell/host, not dotenv files
RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == 'test'
load_dotenv(BASE_DIR / '.env.local', override=False)
load_dotenv(BASE_DIR / '.env', override=False)
if RUNNING_TESTS and 'DATABASE_URL' not in _HOST_ENV_NAMES:
    # A DATABASE_URL in .env/.env.local usually points at the real (often
    # production) database; tests would create and drop a database there.
    # Tests use SQLite unless DATABASE_URL is set in the environment itself,
    # as CI does for its PostgreSQL run.
    os.environ.pop('DATABASE_URL', None)

def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    value = value.strip().lower()
    if value in {'1', 'true', 'yes', 'on'}:
        return True
    if value in {'0', 'false', 'no', 'off', ''}:
        return False
    raise ImproperlyConfigured(f'{name} must be a boolean value.')


DEBUG = _env_bool('DJANGO_DEBUG', default=False)

_vercel_hosts = ','.join(filter(None, (
    os.environ.get('VERCEL_URL', '').strip(),
    os.environ.get('VERCEL_PROJECT_PRODUCTION_URL', '').strip(),
)))
_default_hosts = 'localhost,127.0.0.1,[::1]' if DEBUG else _vercel_hosts
_configured_hosts = os.environ.get('DJANGO_ALLOWED_HOSTS', _default_hosts)
ALLOWED_HOSTS = list(dict.fromkeys(
    host.strip() for host in f'{_configured_hosts},{_vercel_hosts}'.split(',')
    if host.strip()
))
if not DEBUG and (not ALLOWED_HOSTS or any(
    not host or '*' in host or host.startswith('.') for host in ALLOWED_HOSTS
)):
    raise ImproperlyConfigured('DJANGO_ALLOWED_HOSTS must list exact production hostnames.')

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '').strip()
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured('DJANGO_SECRET_KEY must be set when DEBUG is disabled.')
    SECRET_KEY = secrets.token_urlsafe(64)
elif not DEBUG and (len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 16):
    raise ImproperlyConfigured('DJANGO_SECRET_KEY must be a unique random value of at least 50 characters in production.')

# Application definition
INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',

    # Local apps
    'accounts',
    'tasks',
    'dashboard',
    'ai_assistant',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'accounts.middleware.WorkspaceTimezoneMiddleware',
    'accounts.middleware.PrivateResponseMiddleware',
    'accounts.middleware.LegalAcceptanceMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'accounts.middleware.PermissionsPolicyMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'accounts.context_processors.theme_context',
                'accounts.context_processors.seo_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

_sqlite_database = {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': BASE_DIR / 'db.sqlite3',
}
DATABASES = {
    'default': {
        **_sqlite_database,
    }
}
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
if not DEBUG and os.environ.get('VERCEL') and not DATABASE_URL:
    raise ImproperlyConfigured('DATABASE_URL must be set on Vercel; SQLite storage is not persistent there.')
# Serverless functions (Vercel) can't reuse a connection between requests, and
# idle persistent connections exhaust Supabase's pooler; default to closing
# them there. Long-running servers (Docker/gunicorn) keep connections open.
_default_conn_max_age = '0' if os.environ.get('VERCEL') else '600'
DB_CONN_MAX_AGE = int(os.environ.get('DJANGO_DB_CONN_MAX_AGE', _default_conn_max_age))
if DATABASE_URL:
    DATABASES['default'] = dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=DB_CONN_MAX_AGE,
        conn_health_checks=DB_CONN_MAX_AGE > 0,
    )
    # A transaction-mode pooler (Supabase port 6543, PgBouncer) can hand each
    # transaction a different server connection, which breaks server-side
    # cursors. Detect Supabase's transaction port or allow an explicit opt-in.
    if DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql' and (
        str(DATABASES['default'].get('PORT')) == '6543'
        or _env_bool('DJANGO_DB_TRANSACTION_POOLER')
    ):
        DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
    if DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql':
        # Require encrypted connections; reject an explicit downgrade in prod.
        db_sslmode = DATABASES['default'].get('OPTIONS', {}).get('sslmode', '')
        if not DEBUG and db_sslmode and db_sslmode not in {'require', 'verify-ca', 'verify-full'}:
            raise ImproperlyConfigured('Production PostgreSQL DATABASE_URL must use a verifying SSL mode.')
        if not DEBUG and not db_sslmode:
            DATABASES['default'].setdefault('OPTIONS', {})['sslmode'] = 'require'
        else:
            DATABASES['default'].setdefault('OPTIONS', {}).setdefault('sslmode', 'require')
else:
    DATABASES['default'].update({
        'ENGINE': os.environ.get('DB_ENGINE', _sqlite_database['ENGINE']),
        'NAME': os.environ.get('DB_NAME', str(_sqlite_database['NAME'])),
        'USER': os.environ.get('DB_USER', ''),
        'PASSWORD': os.environ.get('DB_PASSWORD', ''),
        'HOST': os.environ.get('DB_HOST', ''),
        'PORT': os.environ.get('DB_PORT', ''),
    })
    if os.environ.get('DB_SSLMODE'):
        DATABASES['default'].setdefault('OPTIONS', {})['sslmode'] = os.environ['DB_SSLMODE']
    if DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql':
        db_sslmode = DATABASES['default'].get('OPTIONS', {}).get('sslmode', '')
        if not DEBUG and db_sslmode and db_sslmode not in {'require', 'verify-ca', 'verify-full'}:
            raise ImproperlyConfigured('Production PostgreSQL settings must use a verifying SSL mode.')
        if not DEBUG and not db_sslmode:
            DATABASES['default'].setdefault('OPTIONS', {})['sslmode'] = 'require'

# Request header holding the real client IP when behind a proxy that sets it
# (Vercel overwrites X-Real-IP with the visitor's address). Never point this
# at a header clients can set themselves when there is no such proxy.
CLIENT_IP_HEADER = os.environ.get(
    'DJANGO_CLIENT_IP_HEADER',
    'HTTP_X_REAL_IP' if os.environ.get('VERCEL') else '',
).strip()

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = Path(os.environ.get('DJANGO_STATIC_ROOT', BASE_DIR / 'staticfiles'))

# Media files (user uploads)
MEDIA_URL = '/media/'
MEDIA_ROOT = Path(os.environ.get('DJANGO_MEDIA_ROOT', BASE_DIR / 'media'))

# Upload storage. Supabase Storage (S3-compatible API) keeps files durable on
# serverless hosts; without it files go to MEDIA_ROOT, which only works on a
# server with a persistent disk. The S3 keys bypass Supabase's row-level
# security, so they belong in server-side environment variables only.
SUPABASE_STORAGE = {
    'bucket_name': os.environ.get('SUPABASE_STORAGE_BUCKET', '').strip(),
    'endpoint_url': os.environ.get('SUPABASE_STORAGE_S3_ENDPOINT', '').strip().rstrip('/'),
    'region_name': os.environ.get('SUPABASE_STORAGE_S3_REGION', '').strip(),
    'access_key': os.environ.get('SUPABASE_STORAGE_S3_ACCESS_KEY_ID', '').strip(),
    'secret_key': os.environ.get('SUPABASE_STORAGE_S3_SECRET_ACCESS_KEY', '').strip(),
}
USE_SUPABASE_STORAGE = any(SUPABASE_STORAGE.values())
if USE_SUPABASE_STORAGE:
    _missing = [name for name, value in SUPABASE_STORAGE.items() if not value]
    if _missing:
        raise ImproperlyConfigured(
            'Supabase Storage is partly configured; missing: ' + ', '.join(_missing) + '.')
    _endpoint = urlparse(SUPABASE_STORAGE['endpoint_url'])
    if (_endpoint.scheme not in {'https', 'http'} or not _endpoint.netloc
            or (not DEBUG and _endpoint.scheme != 'https')):
        raise ImproperlyConfigured('SUPABASE_STORAGE_S3_ENDPOINT must be an HTTPS URL.')
    _default_storage = {
        'BACKEND': 'config.storage.SupabaseMediaStorage',
        'OPTIONS': dict(SUPABASE_STORAGE),
    }
else:
    _default_storage = {'BACKEND': 'django.core.files.storage.FileSystemStorage'}

# Serverless filesystems are read-only and wiped between requests, so local
# storage cannot accept uploads there; forms say so instead of crashing.
UPLOADS_ENABLED = USE_SUPABASE_STORAGE or not os.environ.get('VERCEL')

# Vercel rejects request bodies over 4.5 MB, so cap files at 4 MB there
# (leaving room for the rest of the form). Elsewhere the default is 10 MB.
MAX_UPLOAD_MB = int(os.environ.get('DJANGO_MAX_UPLOAD_MB', '4' if os.environ.get('VERCEL') else '10'))
MAX_ATTACHMENT_SIZE = MAX_UPLOAD_MB * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = MAX_ATTACHMENT_SIZE
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_ATTACHMENT_SIZE + 1024 * 1024

STORAGES = {
    'default': _default_storage,
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

if not DEBUG:
    MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')
    STORAGES['staticfiles'] = {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    }
    SECURE_SSL_REDIRECT = _env_bool('DJANGO_SECURE_SSL_REDIRECT', default=True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_HSTS_SECONDS', '31536000'))
    if SECURE_HSTS_SECONDS < 0:
        raise ImproperlyConfigured('DJANGO_HSTS_SECONDS cannot be negative.')
    SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool('DJANGO_HSTS_INCLUDE_SUBDOMAINS')
    SECURE_HSTS_PRELOAD = _env_bool('DJANGO_HSTS_PRELOAD')
    CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.environ.get(
        'DJANGO_CSRF_TRUSTED_ORIGINS', ''
    ).split(',') if origin.strip()]
    for origin in CSRF_TRUSTED_ORIGINS:
        parsed_origin = urlparse(origin)
        if (parsed_origin.scheme != 'https' or not parsed_origin.netloc
                or parsed_origin.username or parsed_origin.password or parsed_origin.path
                or parsed_origin.query or parsed_origin.fragment):
            raise ImproperlyConfigured('Production CSRF trusted origins must be HTTPS origins without paths.')
    if _env_bool('DJANGO_BEHIND_TLS_PROXY'):
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'

EMAIL_BACKEND = os.environ.get('DJANGO_EMAIL_BACKEND', '').strip() or (
    'django.core.mail.backends.console.EmailBackend'
    if DEBUG else 'django.core.mail.backends.smtp.EmailBackend'
)
EMAIL_HOST = os.environ.get('DJANGO_EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('DJANGO_EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('DJANGO_EMAIL_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('DJANGO_EMAIL_PASSWORD', '')
EMAIL_USE_TLS = _env_bool('DJANGO_EMAIL_USE_TLS', default=True)
DEFAULT_FROM_EMAIL = os.environ.get('DJANGO_DEFAULT_FROM_EMAIL', 'WorkDesk <noreply@localhost>')
CONTACT_EMAIL = os.environ.get('DJANGO_CONTACT_EMAIL', '').strip()
PUBLIC_BASE_URL = os.environ.get('DJANGO_PUBLIC_BASE_URL', '').strip().rstrip('/')


def _first_env(*names):
    for name in names:
        value = os.environ.get(name, '').strip()
        if value:
            return value
    return ''


# Also accept the names in Supabase's "Connect" snippet for Next.js, which
# people often paste as-is. Both values are public (URL and publishable key).
SUPABASE_URL = _first_env('SUPABASE_URL', 'NEXT_PUBLIC_SUPABASE_URL').rstrip('/')
SUPABASE_ANON_KEY = _first_env(
    'SUPABASE_ANON_KEY', 'NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY', 'NEXT_PUBLIC_SUPABASE_ANON_KEY',
)
if bool(SUPABASE_URL) != bool(SUPABASE_ANON_KEY):
    raise ImproperlyConfigured('SUPABASE_URL and SUPABASE_ANON_KEY must be configured together.')
if SUPABASE_URL:
    _supabase_url = urlparse(SUPABASE_URL)
    if (_supabase_url.scheme != 'https' or not _supabase_url.netloc
            or _supabase_url.username or _supabase_url.password
            or _supabase_url.path or _supabase_url.query or _supabase_url.fragment):
        raise ImproperlyConfigured('SUPABASE_URL must be an HTTPS origin without a path or credentials.')
GA4_MEASUREMENT_ID = os.environ.get('GA4_MEASUREMENT_ID', '').strip()
GOOGLE_SITE_VERIFICATION = os.environ.get('GOOGLE_SITE_VERIFICATION', '').strip()
GOOGLE_PLAY_STORE_URL = os.environ.get('GOOGLE_PLAY_STORE_URL', '').strip()
APPLE_APP_STORE_URL = os.environ.get('APPLE_APP_STORE_URL', '').strip()
for store_url, allowed_host, setting_name in (
    (GOOGLE_PLAY_STORE_URL, 'play.google.com', 'GOOGLE_PLAY_STORE_URL'),
    (APPLE_APP_STORE_URL, 'apps.apple.com', 'APPLE_APP_STORE_URL'),
):
    parsed_store_url = urlparse(store_url)
    if store_url and (parsed_store_url.scheme != 'https'
                      or parsed_store_url.hostname != allowed_host
                      or parsed_store_url.username or parsed_store_url.password):
        raise ImproperlyConfigured(f'{setting_name} must be a valid HTTPS listing URL on {allowed_host}.')
if PUBLIC_BASE_URL:
    _public_url = urlparse(PUBLIC_BASE_URL)
    if (_public_url.scheme not in {'https', 'http'} or not _public_url.netloc
            or _public_url.username or _public_url.password or _public_url.path
            or _public_url.query or _public_url.fragment):
        raise ImproperlyConfigured('DJANGO_PUBLIC_BASE_URL must be an origin without a path, query, or fragment.')
    if not DEBUG and _public_url.scheme != 'https':
        raise ImproperlyConfigured('DJANGO_PUBLIC_BASE_URL must use HTTPS when DEBUG is disabled.')
if GA4_MEASUREMENT_ID and not re.fullmatch(r'G-[A-Z0-9]+', GA4_MEASUREMENT_ID):
    raise ImproperlyConfigured('GA4_MEASUREMENT_ID must be a valid G- measurement identifier.')
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Custom user model
AUTH_USER_MODEL = 'accounts.User'

# Auth redirects
LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'dashboard:home'
LOGOUT_REDIRECT_URL = 'accounts:home'

# Messages -> Bootstrap alert classes
from django.contrib.messages import constants as messages  # noqa: E402

MESSAGE_TAGS = {
    messages.DEBUG: 'secondary',
    messages.INFO: 'info',
    messages.SUCCESS: 'success',
    messages.WARNING: 'warning',
    messages.ERROR: 'danger',
}

# The test suite creates hundreds of users; real password hashing (deliberately
# slow) dominated its run time. Only applies to `manage.py test`.
if RUNNING_TESTS:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    # .env is loaded for tests too; never let the suite write into a real
    # bucket by accident. Opt in with DJANGO_TEST_REMOTE_STORAGE=true (CI does,
    # against a throwaway S3 server).
    if USE_SUPABASE_STORAGE and not _env_bool('DJANGO_TEST_REMOTE_STORAGE'):
        USE_SUPABASE_STORAGE = False
        STORAGES['default'] = {'BACKEND': 'django.core.files.storage.FileSystemStorage'}
        UPLOADS_ENABLED = True
