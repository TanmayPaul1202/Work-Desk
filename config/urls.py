from django.urls import include, path
from django.views.generic import RedirectView

from tasks.views import protected_media
from .views import healthz, offline, robots, service_worker, sitemap

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('service-worker.js', service_worker, name='service_worker'),
    path('offline/', offline, name='offline'),
    path('sitemap.xml', sitemap, name='sitemap'),
    path('robots.txt', robots, name='robots'),
    path('admin/', RedirectView.as_view(pattern_name='dashboard:home', permanent=False), name='workdesk-admin-redirect'),
    path('', include('accounts.urls')),
    path('app/', include('dashboard.urls')),
    path('app/', include('tasks.urls')),
    path('assistant/', include('ai_assistant.urls')),
    path('media/<path:path>', protected_media, name='protected_media'),
]

handler404 = 'config.views.page_not_found'
