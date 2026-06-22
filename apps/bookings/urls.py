from django.urls import path
from . import views

app_name = 'bookings'

urlpatterns = [
    path('', views.booking_list, name='list'),
    path('api/create/', views.api_create_booking, name='api_create_booking'),
    path('api/<int:booking_id>/cancel/', views.api_cancel_booking, name='api_cancel_booking'),
    path('<int:booking_id>/receipt/', views.download_receipt, name='download_receipt'),
    path('<int:pk>/', views.booking_detail, name='detail'),
]
