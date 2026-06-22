from django.urls import path
from . import views

app_name = 'provider'

urlpatterns = [
    # Authentication
    path('login/', views.provider_login, name='login'),
    path('register/', views.provider_register, name='register'),
    path('password-reset/', views.provider_password_reset, name='password_reset'),
    path('logout/', views.provider_logout, name='logout'),
    
    # Dashboard & Profile
    path('dashboard/', views.dashboard, name='dashboard'),
    path('api/dashboard-stats/', views.api_dashboard_stats, name='api_dashboard_stats'),
    path('kyc/', views.kyc_verification, name='kyc'),
    path('kyc/upload/', views.kyc_upload, name='kyc_upload'),
    path('profile/', views.profile, name='profile'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),
    
    # Services Management
    path('services/', views.services_list, name='services'),
    path('services/add/', views.add_service, name='add_service'),
    
    # Earnings & Payments
    path('earnings/', views.earnings, name='earnings'),

    # Booking Management
    path('bookings/', views.booking_list, name='booking_list'),
    path('bookings/<int:booking_id>/status/', views.update_booking_status, name='update_booking_status'),
    path('api/bookings/', views.api_provider_bookings, name='api_provider_bookings'),
    path('api/bookings/<int:booking_id>/status/', views.api_update_booking_status, name='api_update_booking_status'),
    
    # Settings
    path('settings/', views.settings, name='settings'),
    path('api/availability/', views.api_availability_status, name='api_availability_status'),
    path('api/notifications/summary/', views.api_provider_notification_summary, name='api_notification_summary'),
    path('api/notifications/mark-read/', views.api_mark_provider_notifications_read, name='api_mark_notifications_read'),
    
    # Reviews & Reputation
    path('reviews/', views.reviews_list, name='reviews'),
]
