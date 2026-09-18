from django.urls import path

from . import views

app_name = 'ai_assistant'

urlpatterns = [
    path('', views.assistant, name='assistant'),
    path('analyze/', views.analyze, name='analyze'),
    path('parse-date/', views.parse_date, name='parse_date'),
]
