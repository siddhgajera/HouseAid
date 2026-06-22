from django.urls import path
from . import views

app_name = 'notifications'

urlpatterns = [
    path('', views.notification_list, name='list'),
    path('api/list/', views.api_notifications, name='api_list'),
    path('mark-all-read/', views.mark_all_read, name='mark_all_read'),
    path('<int:notification_id>/read/', views.mark_as_read, name='mark_as_read'),
    path('api/mark-read/', views.mark_as_read, name='api_mark_read'),
]
