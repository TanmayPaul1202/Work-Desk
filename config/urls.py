from django.contrib import admin
from django.urls import include, path

from tasks.views import protected_media
from .views import healthz

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('django-admin/', admin.site.urls),
    path('', include('accounts.urls')),
    path('app/', include('dashboard.urls')),
    path('app/', include('tasks.urls')),
    path('assistant/', include('ai_assistant.urls')),
    path('media/<path:path>', protected_media, name='protected_media'),
]
