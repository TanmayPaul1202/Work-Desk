from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from django.shortcuts import render
from xml.sax.saxutils import escape
from django.conf import settings


PUBLIC_SITEMAP_PATHS = ('accounts:home', 'accounts:about', 'accounts:contact',
                       'accounts:privacy_policy', 'accounts:terms',
                       'accounts:cookies_policy', 'accounts:refund_policy')


@require_GET
def sitemap(request):
    base = settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')
    urls = ''.join(
        f'<url><loc>{escape(base)}{reverse(name)}</loc></url>'
        for name in PUBLIC_SITEMAP_PATHS
    )
    return HttpResponse(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f'{urls}</urlset>', content_type='application/xml; charset=utf-8')


@require_GET
def robots(request):
    base = settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')
    return HttpResponse(
        'User-agent: *\nAllow: /\nDisallow: /app/\nDisallow: /assistant/\n'
        'Disallow: /users/\n'
        f'Sitemap: {base}/sitemap.xml\n', content_type='text/plain; charset=utf-8')


def page_not_found(request, exception):
    return render(request, '404.html', status=404)


@require_GET
def healthz(request):
    """A minimal readiness probe that verifies the configured database."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({'status': 'unavailable'}, status=503)
    return JsonResponse({'status': 'ok'})


@require_GET
def service_worker(request):
    """Serve the worker from the origin root so it can control the whole app."""
    path = settings.BASE_DIR / 'static' / 'js' / 'service-worker.js'
    response = HttpResponse(path.read_text(encoding='utf-8'), content_type='application/javascript; charset=utf-8')
    response['Cache-Control'] = 'no-cache'
    response['Service-Worker-Allowed'] = '/'
    return response


@require_GET
def offline(request):
    return render(request, 'offline.html')
