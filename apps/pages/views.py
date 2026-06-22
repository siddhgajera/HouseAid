"""
Pages Views - Static page views for template compatibility
"""
from django.shortcuts import render


def terms(request):
    """Terms of Service page"""
    return render(request, 'pages/terms.html')


def privacy(request):
    """Privacy Policy page"""
    return render(request, 'pages/privacy.html')


def about(request):
    """About Us page"""
    return render(request, 'pages/about.html')


def how_it_works(request):
    """How It Works page"""
    return render(request, 'pages/how_it_works.html')


def become_provider(request):
    """Become a Provider page"""
    return render(request, 'pages/become_provider.html')
