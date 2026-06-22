"""
Payments Views
"""
from decimal import Decimal, InvalidOperation
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.urls import reverse
from django.db import transaction

from apps.payments.models import WalletTransaction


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


@login_required
def checkout(request, booking_id):
    """Checkout page"""
    from apps.bookings.models import Booking
    booking = get_object_or_404(Booking, id=booking_id, customer=request.user)
    payment_meta = _extract_payment_meta(booking.notes)
    if booking.status not in {'accepted', 'in_progress', 'completed'}:
        return redirect('bookings:detail', pk=booking.id)

    service = booking.service
    base_price = float(getattr(service, 'base_price', 0) or 0)
    visit_fee = float(getattr(service, 'visit_fee', 0) or 0)
    gst_rate = float(getattr(service, 'tax_percentage', 0) or 0)
    subtotal = round(base_price + visit_fee, 2)
    gst_amount = round((subtotal * gst_rate) / 100, 2)
    total_amount = float(booking.total_amount or 0)

    return render(request, 'payments/checkout.html', {
        'booking': booking,
        'payment_method': ('upi' if (payment_meta.get('method') or 'cash') == 'cash' else (payment_meta.get('method') or 'upi')).replace('_', ' ').title(),
        'service_amount': base_price,
        'visit_fee': visit_fee,
        'subtotal': subtotal,
        'gst_rate': gst_rate,
        'gst_amount': gst_amount,
        'total_amount': total_amount,
    })


@login_required
@require_POST
def process_payment(request):
    """Process payment (HTMX)"""
    from apps.bookings.models import Booking
    booking_id = request.POST.get('booking_id')
    booking = get_object_or_404(Booking, id=booking_id, customer=request.user)
    meta = _extract_payment_meta(booking.notes)
    method = (meta.get('method') or 'cash').lower()
    # Legacy bookings may carry cash method; allow pay-now flow after acceptance.
    if method == 'cash':
        method = 'upi'
    if booking.status not in {'accepted', 'in_progress', 'completed'}:
        return redirect('bookings:detail', pk=booking.id)
    if (meta.get('status') or 'pending').lower() == 'paid':
        return redirect(f"{reverse('payments:success')}?booking_id={booking.id}")

    with transaction.atomic():
        profile = request.user.profile
        amount = _safe_decimal(booking.total_amount)
        if amount <= 0:
            return redirect(f"{reverse('payments:failed')}?booking_id={booking.id}")
        if profile.wallet_balance < amount:
            return redirect(f"{reverse('payments:failed')}?booking_id={booking.id}")

        profile.wallet_balance = profile.wallet_balance - amount
        profile.save(update_fields=['wallet_balance'])

        booking.notes = _upsert_payment_meta(
            booking.notes,
            method=method,
            status='paid',
            paid_at=timezone.now().isoformat(),
        )
        booking.save(update_fields=['notes', 'updated_at'])

        WalletTransaction.objects.create(
            user=request.user,
            tx_type='service_payment',
            title=booking.service.title if booking.service else f"Service Booking #{booking.id}",
            amount=amount,
            is_credit=False,
            ref_id=f"BKG{booking.id}",
            method='Wallet Debit',
            metadata={'booking_id': booking.id, 'payment_method': method},
        )

    return redirect(f"{reverse('payments:success')}?booking_id={booking.id}")


@login_required
def payment_success(request):
    """Payment success page"""
    from apps.bookings.models import Booking
    booking_id = request.GET.get('booking_id')
    booking = None
    if booking_id:
        booking = Booking.objects.filter(id=booking_id, customer=request.user).first()
    return render(request, 'payments/success.html', {'booking': booking})


@login_required
def payment_failed(request):
    """Payment failed page"""
    from apps.bookings.models import Booking
    booking_id = request.GET.get('booking_id')
    booking = None
    if booking_id:
        booking = Booking.objects.filter(id=booking_id, customer=request.user).first()
    return render(request, 'payments/failed.html', {'booking': booking})


@login_required
def invoice(request, booking_id):
    """View invoice for a booking"""
    from apps.bookings.models import Booking
    booking = get_object_or_404(Booking, id=booking_id, customer=request.user)
    return render(request, 'payments/invoice.html', {'booking': booking})


@login_required
def wallet(request):
    """User wallet and transaction history"""
    return render(request, 'payments/wallet.html')


def _safe_decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0')


def _build_wallet_snapshot(request, tx_filter='all'):
    user = request.user
    profile = user.profile

    tx_qs = WalletTransaction.objects.filter(user=user).order_by('-created_at')
    if tx_filter and tx_filter != 'all':
        tx_qs = tx_qs.filter(tx_type=tx_filter)

    summary_qs = WalletTransaction.objects.filter(user=user)
    total_added = sum((_safe_decimal(tx.amount) for tx in summary_qs.filter(tx_type='added_money')), Decimal('0'))
    total_withdrawn = sum((_safe_decimal(tx.amount) for tx in summary_qs.filter(tx_type='withdrawal')), Decimal('0'))
    total_refunds = sum((_safe_decimal(tx.amount) for tx in summary_qs.filter(tx_type='refund')), Decimal('0'))
    total_spent = sum((_safe_decimal(tx.amount) for tx in summary_qs.filter(tx_type='service_payment')), Decimal('0'))

    transactions = []
    for tx in tx_qs[:100]:
        transactions.append({
            'type': tx.tx_type,
            'title': tx.title,
            'amount': float(tx.amount),
            'is_credit': bool(tx.is_credit),
            'timestamp': tx.created_at.isoformat(),
            'ref_id': tx.ref_id,
            'method': tx.method,
        })

    balance = _safe_decimal(profile.wallet_balance)

    return {
        'balance': float(balance),
        'summary': {
            'total_added': float(total_added),
            'total_spent': float(total_spent),
            'total_refunds': float(total_refunds),
            'total_withdrawn': float(total_withdrawn),
        },
        'transactions': transactions,
        'account_id': f"**** {str(user.id).zfill(4)[-4:]}",
        'payment_methods': [
            {
                'label': 'UPI ID',
                'masked': f"{user.username[:12]}@upi",
                'is_default': True,
            }
        ]
    }


@login_required
def api_wallet_data(request):
    tx_filter = request.GET.get('type', 'all')
    snapshot = _build_wallet_snapshot(request, tx_filter=tx_filter)
    return JsonResponse({
        'success': True,
        **snapshot
    })


@login_required
@require_POST
def api_add_money(request):
    amount = _safe_decimal(request.POST.get('amount', '0'))
    method = (request.POST.get('method') or 'UPI').strip()
    if amount <= 0:
        return JsonResponse({'success': False, 'error': 'Amount must be greater than 0'}, status=400)
    if amount > Decimal('100000'):
        return JsonResponse({'success': False, 'error': 'Amount exceeds limit'}, status=400)

    profile = request.user.profile
    profile.wallet_balance = _safe_decimal(profile.wallet_balance) + amount
    profile.save(update_fields=['wallet_balance'])

    WalletTransaction.objects.create(
        user=request.user,
        tx_type='added_money',
        title='Added to Wallet',
        amount=amount,
        is_credit=True,
        ref_id=f"TOP{timezone.now().strftime('%y%m%d%H%M%S')}",
        method=method,
    )
    return JsonResponse({'success': True})


@login_required
@require_POST
def api_withdraw_money(request):
    amount = _safe_decimal(request.POST.get('amount', '0'))
    method = (request.POST.get('method') or 'Bank Transfer').strip()
    if amount <= 0:
        return JsonResponse({'success': False, 'error': 'Amount must be greater than 0'}, status=400)

    profile = request.user.profile
    current_balance = _safe_decimal(profile.wallet_balance)
    if amount > current_balance:
        return JsonResponse({'success': False, 'error': 'Insufficient wallet balance'}, status=400)

    profile.wallet_balance = current_balance - amount
    profile.save(update_fields=['wallet_balance'])

    WalletTransaction.objects.create(
        user=request.user,
        tx_type='withdrawal',
        title='Withdrawal',
        amount=amount,
        is_credit=False,
        ref_id=f"WDR{timezone.now().strftime('%y%m%d%H%M%S')}",
        method=method,
    )
    return JsonResponse({'success': True})

