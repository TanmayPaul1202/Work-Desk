from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.home, name='home'),
    path('about/', views.about, name='about'),
    path('contact/', views.contact, name='contact'),
    path('privacy/', views.privacy_policy, name='privacy_policy'),
    path('terms/', views.terms_of_service, name='terms'),
    path('cookies/', views.cookies_policy, name='cookies_policy'),
    path('refunds/', views.refund_policy, name='refund_policy'),
    path('privacy/request/', views.privacy_request, name='privacy_request'),
    path('terms/accept/', views.accept_policies, name='accept_policies'),
    path('app/privacy-requests/', views.privacy_requests_admin, name='privacy_requests_admin'),
    path('app/privacy-requests/<int:pk>/status/', views.privacy_request_update, name='privacy_request_update'),
    path('login/', views.AppLoginView.as_view(), name='login'),
    path('logout/', views.AppLogoutView.as_view(), name='logout'),
    path('signup/', views.signup, name='signup'),
    path('signup/slug-availability/', views.signup_slug_availability, name='signup_slug_availability'),
    path('signup/verify/', views.verify_workspace_signup, name='verify_signup'),
    path('w/<slug:slug>/', views.workspace_entry, name='workspace_entry'),
    path('password/forgot/', views.forgot_password, name='forgot_password'),
    path('account/set-password/', views.set_password, name='set_password'),
    path('profile/', views.profile, name='profile'),
    path('profile/password-email/', views.profile_password_email, name='profile_password_email'),

    # Admin-only user management (custom UI)
    path('users/', views.user_list, name='user_list'),
    path('users/new/', views.user_create, name='user_create'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/toggle/', views.user_toggle_active, name='user_toggle_active'),
    path('users/<int:pk>/delete/', views.user_delete, name='user_delete'),
    path('users/<int:pk>/password-email/', views.user_send_password_email, name='user_send_password_email'),
]
