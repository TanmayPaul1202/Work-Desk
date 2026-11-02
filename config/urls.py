from django.urls import include, path
from django.views.generic import RedirectView

from tasks.views import protected_media
from .views import healthz

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('admin/', RedirectView.as_view(pattern_name='dashboard:home', permanent=False), name='workdesk-admin-redirect'),
    path('', include('accounts.urls')),
    path('app/', include('dashboard.urls')),
    path('app/', include('tasks.urls')),
    path('assistant/', include('ai_assistant.urls')),
    path('media/<path:path>', protected_media, name='protected_media'),
]
