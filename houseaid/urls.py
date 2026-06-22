"""
URL configuration for houseaid project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import render


# Simple view for home page
def home(request):
    """Home page"""
    return render(request, 'home.html')


urlpatterns = [
    # Django Admin
    path('django-admin/', admin.site.urls),
    
    # Allauth URLs for social auth
    path('accounts/', include('allauth.urls')),
    
    # ========== HOME ==========
    path('', home, name='home'),
    
    # ========== APP ROUTES (Namespaced) ==========
    # Users: login, register, dashboard, profile, etc.
    path('user/', include('apps.accounts.urls', namespace='users')),
    
    # Services: list, search, categories, detail
    path('services/', include('apps.core.urls', namespace='services')),
    
    # Bookings: list, detail, create, cancel, history
    path('bookings/', include('apps.bookings.urls', namespace='bookings')),
    
    # Payments: checkout, process
    path('payments/', include('apps.payments.urls', namespace='payments')),
    
    # Notifications
    path('notifications/', include('apps.notifications.urls', namespace='notifications')),
    
    # Support: help, contact, live chat
    path('support/', include('apps.support.urls', namespace='support')),
    
    # Static Pages: terms, privacy, about
    path('pages/', include('apps.pages.urls', namespace='pages')),
    
    # ========== PROVIDER MODULE ==========
    path('provider/', include('apps.provider.urls', namespace='provider')),
    
    # ========== ADMIN MODULE ==========
    path('admin-panel/', include('apps.admin_dashboard.urls', namespace='admin_dashboard')),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

