from django.urls import path
from . import views

app_name = 'admin_dashboard'

urlpatterns = [
    path('logout/', views.admin_logout, name='logout'),
    path('', views.dashboard, name='dashboard'),
    path('api/dashboard-stats/', views.api_dashboard_stats, name='api_dashboard_stats'),
    path('api/notifications/summary/', views.api_admin_notification_summary, name='api_notification_summary'),
    path('api/notifications/mark-read/', views.api_mark_admin_notifications_read, name='api_mark_notifications_read'),
    path('users/', views.user_management, name='user_management'),
    path('users/block/<int:user_id>/', views.block_user, name='block_user'),
    path('users/delete/<int:user_id>/', views.delete_user, name='delete_user'),
    path('providers/', views.provider_management, name='provider_management'),
    path('providers/verify/<int:provider_id>/', views.verify_provider, name='verify_provider'),
    path('bookings/', views.booking_management, name='booking_management'),
    path('bookings/<int:booking_id>/status/', views.update_booking_status_admin, name='update_booking_status_admin'),
    path('categories/', views.category_management, name='category_management'),
    path('users/block/<int:user_id>/', views.block_user, name='block_user'),
    path('finance/', views.financial_management, name='financial_management'),
    path('support/', views.support_center, name='support_center'),
    path('support/api/list/', views.api_support_complaints, name='api_support_complaints'),
    path('support/<int:complaint_id>/update/', views.update_complaint, name='update_complaint'),
    path('support/<int:complaint_id>/api/update/', views.api_update_complaint, name='api_update_complaint'),
    path('promotions/', views.promotions_manager, name='promotions_manager'),
    path('users/promote/<int:user_id>/', views.promote_user, name='promote_user'),
]
