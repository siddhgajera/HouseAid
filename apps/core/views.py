"""
Services (Core) Views
"""
from datetime import datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.db.models import Q

from apps.bookings.models import Booking
from apps.bookings.booking_window import next_valid_booking_time, validate_booking_window
from .models import Category, Service, ServiceProvider
from .provider_approval import approved_core_provider_q


def service_list(request):
    """List all services"""
    services = Service.objects.filter(
        is_active=True,
        is_available=True,
    ).filter(
        approved_core_provider_q('provider__')
    ).select_related('provider', 'category')
    categories = Category.objects.filter(is_active=True)
    return render(request, 'services/service_list.html', {
        'services': services,
        'categories': categories,
    })


def service_search(request):
    """Search services (HTMX partial)"""
    query = request.GET.get('q', '')
    category = request.GET.get('category', '')
    # TODO: Implement search logic
    return render(request, 'services/_service_grid.html', {
        'query': query,
        'category': category
    })


def categories(request):
    """List all service categories"""
    category_list = Category.objects.filter(is_active=True)
    return render(request, 'services/categories.html', {'categories': category_list})


def service_detail(request, service_id):
    """Service detail page"""
    service = get_object_or_404(
        Service.objects.select_related('provider', 'provider__user', 'category').filter(
            approved_core_provider_q('provider__')
        ),
        id=service_id,
        is_active=True,
    )
    related_services = Service.objects.filter(
        provider=service.provider,
        is_active=True,
        is_available=True,
    ).exclude(id=service.id).order_by('base_price')[:4]
    provider_reviews = service.provider.reviews.select_related('customer').order_by('-created_at')[:5]
    return render(request, 'services/detail.html', {
        'service': service,
        'related_services': related_services,
        'provider_reviews': provider_reviews,
    })


def toggle_favorite(request, service_id):
    """Toggle favorite status for a service"""
    if request.method == 'POST':
        # TODO: Toggle favorite
        return JsonResponse({'success': True, 'is_favorite': True})
    return JsonResponse({'error': 'POST required'}, status=405)


def _serialize_provider_option(provider, matched_service):
    full_name = provider.user.get_full_name().strip()
    display_name = provider.business_name or full_name or provider.user.username
    return {
        'id': provider.id,
        'name': display_name,
        'rating': float(provider.rating or 0),
        'review_count': provider.review_count or 0,
        'completed_jobs': provider.completed_jobs or 0,
        'is_available': provider.is_available,
        'service_id': matched_service.id,
        'service_title': matched_service.title,
        'price': float(matched_service.total_price),
        'duration_minutes': matched_service.duration_minutes,
        'avatar_initials': ''.join([n[0].upper() for n in display_name.split()[:2]]) or display_name[:2].upper(),
        'avatar_color': ['blue', 'indigo', 'green', 'orange', 'pink', 'red'][provider.id % 6],
    }


def service_available_providers(request, service_id):
    """Live provider availability for a service category."""
    service = get_object_or_404(Service, id=service_id, is_active=True)
    service_options = (
        Service.objects.filter(
            category=service.category,
            is_active=True,
            is_available=True,
            provider__is_available=True,
        ).filter(
            approved_core_provider_q('provider__')
        )
        .select_related('provider', 'provider__user')
        .order_by('-provider__rating', 'total_price')
    )

    provider_options = []
    seen_provider_ids = set()
    for option in service_options:
        provider = option.provider
        if provider.id in seen_provider_ids:
            continue
        seen_provider_ids.add(provider.id)
        provider_options.append(_serialize_provider_option(provider, option))

    return JsonResponse({
        'service_id': service.id,
        'providers': provider_options,
        'count': len(provider_options),
        'server_time': timezone.now().isoformat(),
    })


@login_required
@require_http_methods(["POST"])
def create_booking_realtime(request, service_id):
    """Create a booking against the selected available provider."""
    service = get_object_or_404(Service, id=service_id, is_active=True)
    provider_id = request.POST.get('provider_id')
    booking_date_raw = request.POST.get('booking_date', '').strip()
    booking_time_raw = request.POST.get('booking_time', '').strip()
    address = request.POST.get('address', '').strip()
    notes = request.POST.get('notes', '').strip()

    if not provider_id:
        return JsonResponse({'success': False, 'error': 'Provider is required.'}, status=400)
    if not address:
        return JsonResponse({'success': False, 'error': 'Address is required.'}, status=400)

    provider = get_object_or_404(
        ServiceProvider.objects.filter(approved_core_provider_q()),
        id=provider_id,
        is_available=True,
    )
    matched_service = (
        Service.objects.filter(
            provider=provider,
            category=service.category,
            is_active=True,
            is_available=True,
        )
        .order_by('base_price', 'visit_fee')
        .first()
    )
    if not matched_service:
        return JsonResponse(
            {'success': False, 'error': 'Selected provider does not currently offer this service.'},
            status=400,
        )

    try:
        booking_date = datetime.strptime(booking_date_raw, '%Y-%m-%d').date() if booking_date_raw else timezone.localdate()
    except ValueError:
        return JsonResponse({'success': False, 'error': 'Invalid booking date.'}, status=400)

    try:
        if booking_time_raw:
            booking_time = datetime.strptime(booking_time_raw, '%H:%M').time()
        else:
            booking_time = next_valid_booking_time()
    except ValueError:
        return JsonResponse({'success': False, 'error': 'Invalid booking time.'}, status=400)

    validation_error = validate_booking_window(booking_date, booking_time)
    if validation_error:
        return JsonResponse({'success': False, 'error': validation_error}, status=400)

    booking = Booking.objects.create(
        customer=request.user,
        service=matched_service,
        provider=provider,
        booking_date=booking_date,
        booking_time=booking_time,
        total_amount=matched_service.total_price,
        notes=notes,
        address=address,
        status='pending',
    )

    # Auto-set provider unavailable immediately for a basic realtime lock.
    provider.is_available = False
    provider.save(update_fields=['is_available'])
    try:
        from apps.provider.models import ServiceProvider as ProviderProfile
        ProviderProfile.objects.filter(user=provider.user).update(availability_status='busy')
    except Exception:
        pass

    return JsonResponse({
        'success': True,
        'booking': {
            'id': booking.id,
            'status': booking.status,
            'service_title': booking.service.title,
            'provider_name': provider.get_full_name(),
            'booking_date': booking.booking_date.isoformat(),
            'booking_time': booking.booking_time.strftime('%H:%M'),
            'total_amount': float(booking.total_amount),
        },
    })

