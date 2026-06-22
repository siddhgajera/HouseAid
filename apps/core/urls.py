from django.urls import path
from . import views

app_name = 'services'

urlpatterns = [
    # Service Discovery
    path('', views.service_list, name='list'),
    path('search/', views.service_search, name='search'),
    path('categories/', views.categories, name='categories'),
    path('<int:service_id>/', views.service_detail, name='detail'),
    path('<int:service_id>/providers/', views.service_available_providers, name='available_providers'),
    path('<int:service_id>/book/', views.create_booking_realtime, name='book_realtime'),
    path('<int:service_id>/favorite/', views.toggle_favorite, name='toggle_favorite'),
]
