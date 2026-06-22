from django.urls import path
from . import views

app_name = 'users'

urlpatterns = [
    # Authentication
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    path('password-reset/', views.password_reset, name='password_reset'),
    
    # User Dashboard & Profile
    path('dashboard/', views.dashboard, name='dashboard'),
    path('providers/', views.providers_list, name='providers_list'),
    path('profile/', views.profile, name='profile'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),
    path('settings/', views.settings, name='settings'),
    path('notification-settings/', views.notification_settings, name='notification_settings'),
    
    # Address Management
    path('profile/address/add/', views.add_address, name='add_address'),
    path('profile/address/delete/<int:address_id>/', views.delete_address, name='delete_address'),
    
    # API Endpoints
    path('api/account-stats/', views.api_account_stats, name='api_account_stats'),
    path('api/bookable-services/', views.api_bookable_services, name='api_bookable_services'),
    path('api/popular-services/', views.api_popular_services, name='api_popular_services'),
    path('api/available-providers/', views.api_available_providers, name='api_available_providers'),
    path('api/user-bookings/', views.api_user_bookings, name='api_user_bookings'),
    path('api/user-bookings/<int:booking_id>/review/', views.api_submit_booking_review, name='api_submit_booking_review'),
    path('api/dashboard-notifications/', views.api_dashboard_notifications, name='api_dashboard_notifications'),
    path('api/dashboard-notifications/mark-read/', views.api_mark_dashboard_notifications_read, name='api_mark_dashboard_notifications_read'),
    path('api/city-suggestions/', views.api_city_suggestions, name='api_city_suggestions'),
    path('api/settings/update/', views.api_update_user_setting, name='api_update_user_setting'),
    path('api/settings/change-password/', views.api_change_password, name='api_change_password'),
    path('api/settings/sessions/logout-others/', views.api_logout_other_sessions, name='api_logout_other_sessions'),
    path('api/settings/delete-account/', views.api_delete_account, name='api_delete_account'),
]
