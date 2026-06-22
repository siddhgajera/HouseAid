from django.urls import path
from . import views

app_name = 'support'

urlpatterns = [
    path('', views.help_page, name='help'),
    path('contact/', views.contact, name='contact'),
    path('live-chat/', views.live_chat, name='live_chat'),
    path('api/issues/', views.api_my_issues, name='api_my_issues'),
    path('api/create/', views.api_create_issue, name='api_create_issue'),
]
