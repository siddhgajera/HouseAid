from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.views.decorators.http import require_POST
from django.db.models import Q
from django.urls import reverse
from datetime import datetime, timedelta

from .models import Booking
from .booking_window import next_valid_booking_time, validate_booking_window
from apps.core.provider_approval import approved_core_provider_q


def _extract_payment_meta(notes):
    text = notes or ''
    meta = {'method': 'cash', 'status': 'pending', 'paid_at': ''}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('[PAYMENT_METHOD]='):
            meta['method'] = line.split('=', 1)[1].strip().lower() or 'cash'
        elif line.startswith('[PAYMENT_STATUS]='):
            meta['status'] = line.split('=', 1)[1].strip().lower() or 'pending'
        elif line.startswith('[PAID_AT]='):
            meta['paid_at'] = line.split('=', 1)[1].strip()
    return meta


def _upsert_payment_meta(notes, method=None, status=None, paid_at=None):
    text = notes or ''
    lines = [line for line in text.splitlines() if line.strip()]
    kept = []
    for line in lines:
        if line.startswith('[PAYMENT_METHOD]=') or line.startswith('[PAYMENT_STATUS]=') or line.startswith('[PAID_AT]='):
            continue
        kept.append(line)
    meta = _extract_payment_meta(text)
    if method is not None:
        meta['method'] = method
    if status is not None:
        meta['status'] = status
    if paid_at is not None:
        meta['paid_at'] = paid_at
    kept.append(f"[PAYMENT_METHOD]={meta['method']}")
    kept.append(f"[PAYMENT_STATUS]={meta['status']}")
    if meta['paid_at']:
        kept.append(f"[PAID_AT]={meta['paid_at']}")
    return '\n'.join(kept).strip()


def _can_download_receipt(booking, payment_meta):
    method = (payment_meta.get('method') or 'cash').lower()
    status = (payment_meta.get('status') or 'pending').lower()
    if method == 'cash':
        return booking.status == 'completed'
    return booking.status in {'accepted', 'in_progress', 'completed'} and status == 'paid'


def _is_online_payment_paid(booking):
    meta = _extract_payment_meta(getattr(booking, 'notes', ''))
    method = (meta.get('method') or 'cash').lower()
    status = (meta.get('status') or 'pending').lower()
    return method in {'upi', 'card', 'netbanking'} and status == 'paid'

@login_required
def booking_list(request):
    """List bookings for user or provider"""
    if hasattr(request.user, 'provider_profile'):
        bookings = Booking.objects.filter(provider=request.user.provider_profile).order_by('-booking_date')
    else:
        bookings = Booking.objects.filter(customer=request.user).order_by('-booking_date')
        
    return render(request, 'bookings/booking_list.html', {'bookings': bookings})

@login_required
def booking_detail(request, pk):
    """Booking details"""
    booking = get_object_or_404(Booking, pk=pk)
    # Permission check
    if booking.customer != request.user and booking.provider.user != request.user:
        return redirect('home')

    service = booking.service
    base_price = float(getattr(service, 'base_price', 0) or 0)
    visit_fee = float(getattr(service, 'visit_fee', 0) or 0)
    gst_rate = float(getattr(service, 'tax_percentage', 0) or 0)
    subtotal = round(base_price + visit_fee, 2)
    gst_amount = round((subtotal * gst_rate) / 100, 2)
    total_amount = float(booking.total_amount or 0)

    computed_total = round(subtotal + gst_amount, 2)
    if total_amount and abs(computed_total - total_amount) > 0.05:
        gst_amount = round(max(total_amount - subtotal, 0), 2)

    bill_summary = {
        'service_amount': base_price,
        'visit_fee': visit_fee,
        'gst_rate': gst_rate,
        'gst_amount': gst_amount,
        'subtotal': subtotal,
        'total': total_amount,
    }
    payment_meta = _extract_payment_meta(booking.notes)
    payment_method_raw = (payment_meta.get('method') or 'cash').lower()
    payment_status_raw = (payment_meta.get('status') or 'pending').lower()
    can_pay_now = (
        booking.status == 'accepted'
        and payment_status_raw != 'paid'
    )
    can_download_receipt = _can_download_receipt(booking, payment_meta)
    payment_method = payment_method_raw.replace('_', ' ').title()
    payment_status = payment_status_raw.title()

    return render(request, 'bookings/booking_detail.html', {
        'booking': booking,
        'bill_summary': bill_summary,
        'payment_method': payment_method,
        'payment_status': payment_status,
        'can_pay_now': can_pay_now,
        'checkout_url': reverse('payments:checkout', args=[booking.id]) if can_pay_now else '',
        'can_download_receipt': can_download_receipt,
        'receipt_url': reverse('bookings:download_receipt', args=[booking.id]),
    })


@login_required
@require_http_methods(["POST"])
def api_create_booking(request):
    """Create booking from user bookings page."""
    from apps.core.models import Service, ServiceProvider

    service_id = request.POST.get('service_id')
    provider_id = request.POST.get('provider_id')
    booking_date_raw = (request.POST.get('booking_date') or '').strip()
    booking_time_raw = (request.POST.get('booking_time') or '').strip()
    address = (request.POST.get('address') or '').strip()
    notes = (request.POST.get('notes') or '').strip()
    payment_method = (request.POST.get('payment_method') or 'cash').strip().lower()

    if not service_id:
        return JsonResponse({'success': False, 'error': 'Service is required.'}, status=400)
    if not provider_id:
        return JsonResponse({'success': False, 'error': 'Provider is required.'}, status=400)
    if not address:
        return JsonResponse({'success': False, 'error': 'Address is required.'}, status=400)

    service = get_object_or_404(Service, id=service_id, is_active=True, is_available=True)
    provider = get_object_or_404(
        ServiceProvider.objects.filter(approved_core_provider_q()),
        id=provider_id,
        is_available=True,
    )
    if service.provider_id != provider.id:
        return JsonResponse({'success': False, 'error': 'Provider is not valid for selected service.'}, status=400)
    if payment_method not in {'cash', 'upi', 'card', 'netbanking'}:
        return JsonResponse({'success': False, 'error': 'Invalid payment method.'}, status=400)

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
        service=service,
        provider=provider,
        booking_date=booking_date,
        booking_time=booking_time,
        total_amount=service.total_price,
        notes=notes,
        address=address,
        status='pending',
    )
    booking.notes = _upsert_payment_meta(
        booking.notes,
        method=payment_method,
        status='pending',
        paid_at='',
    )
    booking.save(update_fields=['notes', 'updated_at'])

    provider.is_available = False
    provider.save(update_fields=['is_available'])
    try:
        from apps.provider.models import ServiceProvider as ProviderProfile
        ProviderProfile.objects.filter(user=provider.user).update(availability_status='busy')
    except Exception:
        pass

    return JsonResponse({
        'success': True,
        'payment_method': payment_method,
        'payment_required': False,
        'checkout_url': '',
        'payment_stage': 'after_provider_accept',
        'booking': {
            'id': booking.id,
            'status': booking.status,
            'service_title': booking.service.title,
            'provider_name': booking.provider.get_full_name(),
            'booking_date': booking.booking_date.isoformat(),
            'booking_time': booking.booking_time.strftime('%H:%M'),
            'total_amount': float(booking.total_amount),
        }
    })


@login_required
@require_POST
def api_cancel_booking(request, booking_id):
    """Cancel an existing booking for the logged-in customer."""
    booking = get_object_or_404(Booking, id=booking_id, customer=request.user)
    if booking.status not in {'pending', 'accepted', 'in_progress'}:
        return JsonResponse({'success': False, 'error': 'This booking cannot be cancelled.'}, status=400)
    if _is_online_payment_paid(booking):
        return JsonResponse({'success': False, 'error': 'Paid bookings cannot be cancelled from user side.'}, status=400)
    cancel_reason = (request.POST.get('cancel_reason') or '').strip()
    cancel_note = (request.POST.get('cancel_note') or '').strip()
    if not cancel_reason:
        return JsonResponse({'success': False, 'error': 'Please select a cancellation reason.'}, status=400)

    booking.status = 'cancelled'
    reason_text = f"Cancellation reason: {cancel_reason}"
    if cancel_note:
        reason_text = f"{reason_text}\nNote: {cancel_note}"
    booking.notes = f"{booking.notes}\n{reason_text}".strip() if booking.notes else reason_text
    booking.save(update_fields=['status', 'notes', 'updated_at'])

    provider = booking.provider
    has_active = Booking.objects.filter(
        provider=provider,
        status__in=['pending', 'accepted', 'in_progress']
    ).exclude(id=booking.id).exists()

    if not has_active:
        provider.is_available = True
        provider.save(update_fields=['is_available'])
        try:
            from apps.provider.models import ServiceProvider as ProviderProfile
            ProviderProfile.objects.filter(user=provider.user).update(availability_status='available')
        except Exception:
            pass

    return JsonResponse({
        'success': True,
        'booking': {
            'id': booking.id,
            'status': booking.status,
            'status_display': booking.get_status_display(),
        }
    })


@login_required
def download_receipt(request, booking_id):
    """Download receipt with billing and payment details."""
    booking = get_object_or_404(Booking, id=booking_id)
    if booking.customer != request.user and booking.provider.user != request.user:
        return redirect('home')

    payment_meta = _extract_payment_meta(booking.notes)
    if not _can_download_receipt(booking, payment_meta):
        return JsonResponse({
            'success': False,
            'error': 'Receipt is available after online payment success, or after completion for cash on service.'
        }, status=400)

    service = booking.service
    base_price = float(getattr(service, 'base_price', 0) or 0)
    visit_fee = float(getattr(service, 'visit_fee', 0) or 0)
    gst_rate = float(getattr(service, 'tax_percentage', 0) or 0)
    subtotal = round(base_price + visit_fee, 2)
    gst_amount = round((subtotal * gst_rate) / 100, 2)
    total_amount = float(booking.total_amount or 0)

    response = render(request, 'bookings/receipt.html', {
        'company_name': 'HouseAid',
        'booking': booking,
        'payment_method': (payment_meta.get('method') or 'cash').replace('_', ' ').title(),
        'payment_status': (payment_meta.get('status') or 'pending').title(),
        'paid_at': payment_meta.get('paid_at') or '',
        'service_amount': base_price,
        'visit_fee': visit_fee,
        'subtotal': subtotal,
        'gst_rate': gst_rate,
        'gst_amount': gst_amount,
        'total_amount': total_amount,
    })
    response['Content-Disposition'] = f'attachment; filename=\"HouseAid_Receipt_BKG{booking.id}.html\"'
    return response
