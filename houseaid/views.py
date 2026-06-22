"""
HouseAid - Main views for the application
"""
from django.shortcuts import render
from django.http import JsonResponse


def home(request):
    """Home/Landing page"""
    return render(request, 'index.html')


def services(request):
    """Browse services page"""
    return render(request, 'user/services.html')


def how_it_works(request):
    """How it works page"""
    return render(request, 'pages/how_it_works.html')


def contact(request):
    """Contact page"""
    return render(request, 'pages/contact.html')


def become_provider(request):
    """Become a provider page"""
    return render(request, 'pages/become_provider.html')


# ========== USER MODULE ==========
def user_dashboard(request):
    """User dashboard"""
    return render(request, 'user/dashboard.html')


def user_profile(request):
    """User profile page"""
    return render(request, 'user/profile.html')


def user_bookings(request):
    """User bookings list"""
    return render(request, 'user/bookings.html')


def login_view(request):
    """Login page"""
    return render(request, 'user/auth/login.html')


def register_view(request):
    """Register page"""
    return render(request, 'user/auth/register.html')


def password_reset(request):
    """Password reset page"""
    return render(request, 'user/auth/password_reset.html')


def password_change(request):
    """Password change page"""
    return render(request, 'user/auth/password_change.html')


# ========== PROVIDER MODULE ==========
def provider_dashboard(request):
    """Provider dashboard"""
    return render(request, 'provider/dashboard.html')


def provider_profile(request):
    """Provider profile page"""
    return render(request, 'provider/profile.html')


def provider_bookings(request):
    """Provider bookings management"""
    return render(request, 'provider/bookings.html')


def provider_earnings(request):
    """Provider earnings page"""
    return render(request, 'provider/earnings.html')


def provider_settings(request):
    """Provider settings page"""
    return render(request, 'provider/settings.html')


# ========== ADMIN MODULE ==========
def admin_dashboard(request):
    """Admin dashboard"""
    return render(request, 'admin/dashboard.html')


def admin_users(request):
    """Admin users management"""
    return render(request, 'admin/users.html')


def admin_providers(request):
    """Admin providers management"""
    return render(request, 'admin/providers.html')


def admin_bookings(request):
    """Admin bookings management"""
    return render(request, 'admin/bookings.html')


def admin_services(request):
    """Admin services management"""
    return render(request, 'admin/services.html')


def admin_payments(request):
    """Admin payments management"""
    return render(request, 'admin/payments.html')


def admin_reports(request):
    """Admin reports page"""
    return render(request, 'admin/reports.html')


def service_detail(request, service_id):
    """Service detail page"""
    return render(request, 'user/service_detail.html', {'service_id': service_id})
