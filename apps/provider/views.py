from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from .models import ServiceProvider, ProviderDocument, ProviderSchedule, ProviderService
from django.db.models import Sum, Avg, Count
from django.db import transaction
from django.utils.text import slugify
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.urls import reverse
from apps.core.models import ServiceProvider as CoreServiceProvider, Category as CoreCategory, Service as CoreService
from apps.core.models import Review as CoreReview

# Import Booking model (will be available once bookings app is fully integrated)
try:
    from apps.bookings.models import Booking
except ImportError:
    Booking = None


def _extract_booking_payment_meta(notes):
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


def _is_payment_captured_for_provider(booking):
    meta = _extract_booking_payment_meta(getattr(booking, 'notes', ''))
    method = (meta.get('method') or 'cash').lower()
    status = (meta.get('status') or 'pending').lower()
    if method == 'cash':
        return booking.status == 'completed'
    return status == 'paid'


def _provider_share_amount(total_amount):
    amount = float(total_amount or 0)
    return round(amount * 0.90, 2)


def _provider_booking_stats(user):
    if Booking is None:
        return {
            'total_bookings': 0,
            'completed_bookings': 0,
            'active_bookings': 0,
            'total_earnings': 0,
        }

    qs = Booking.objects.filter(provider__user=user)
    total_bookings = qs.count()
    completed_bookings = qs.filter(status='completed').count()
    active_bookings = qs.filter(status__in=['pending', 'accepted', 'in_progress']).count()
    total_earnings = 0
    for booking in qs:
        if _is_payment_captured_for_provider(booking):
            total_earnings += _provider_share_amount(booking.total_amount)
    return {
        'total_bookings': total_bookings,
        'completed_bookings': completed_bookings,
        'active_bookings': active_bookings,
        'total_earnings': total_earnings,
    }


def _provider_profile_status(provider):
    service_count = provider.services.count()
    checks = [
        bool((provider.business_name or '').strip()),
        bool((provider.phone or '').strip()),
        bool((provider.address or '').strip()),
        bool((provider.city or '').strip()),
        bool((provider.bio or '').strip()),
        bool((provider.years_of_experience or 0) > 0),
        bool((provider.hourly_rate or 0) > 0),
        bool((provider.aadhar_number or '').strip()),
        bool((provider.pan_number or '').strip()),
        bool((provider.bank_account_holder or '').strip()),
        bool((provider.bank_account_number or '').strip()),
        bool((provider.bank_ifsc_code or '').strip()),
        bool(provider.is_verified),
        bool(service_count > 0),
    ]
    completion_percent = int(round((sum(1 for c in checks if c) / len(checks)) * 100))
    return {
        'service_count': service_count,
        'completion_percent': completion_percent,
    }


def _sync_core_provider(user, provider):
    """Mirror provider account into user-facing core provider profile."""
    core_provider, _ = CoreServiceProvider.objects.update_or_create(
        user=user,
        defaults={
            'business_name': provider.business_name or user.get_full_name() or user.username,
            'description': provider.bio or '',
            'phone': provider.phone or '',
            'address': provider.address or '',
            'is_available': provider.availability_status == 'available',
            'is_verified': bool(provider.is_verified),
            'rating': provider.average_rating or 0,
            'review_count': provider.total_reviews or 0,
            'completed_jobs': provider.completed_bookings or 0,
        },
    )
    return core_provider


def _ensure_provider_profile(user):
    """
    Ensure provider-app profile exists for legacy accounts that only have
    core provider profile data.
    """
    if hasattr(user, 'service_provider'):
        return user.service_provider

    core_profile = CoreServiceProvider.objects.filter(user=user).first()
    if core_profile is None:
        return None

    with transaction.atomic():
        profile, _ = ServiceProvider.objects.get_or_create(
            user=user,
            defaults={
                'provider_type': 'individual',
                'business_name': core_profile.business_name or user.get_full_name() or user.username,
                'phone': core_profile.phone or '',
                'address': core_profile.address or '',
                'city': '',
                'availability_status': 'available' if core_profile.is_available else 'offline',
                'is_verified': bool(core_profile.is_verified),
                'verification_status': 'approved' if core_profile.is_verified else 'pending',
                'average_rating': float(core_profile.rating or 0),
                'total_reviews': int(core_profile.review_count or 0),
                'completed_bookings': int(core_profile.completed_jobs or 0),
            },
        )
    return profile


def _provider_is_admin_approved(provider, core_provider=None):
    if provider is None:
        return False
    if not provider.is_verified or provider.verification_status != 'approved':
        return False
    if not provider.is_active or provider.is_blocked:
        return False
    if core_provider is None:
        core_provider = CoreServiceProvider.objects.filter(user=provider.user).first()
    return bool(core_provider and core_provider.is_verified)


def _resolve_core_category(raw_category):
    name = (raw_category or 'General').strip() or 'General'
    slug = slugify(name) or 'general'
    category = CoreCategory.objects.filter(slug=slug).first()
    if category:
        return category

    base_slug = slug
    counter = 1
    while CoreCategory.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{counter}"
        counter += 1

    return CoreCategory.objects.create(
        name=name,
        slug=slug,
        icon='fas fa-tools',
        description=f"{name} services",
        is_active=True,
    )


def _normalize_login_id(value):
    text = (value or '').strip()
    for ch in ('\u200b', '\u200c', '\u200d', '\ufeff', '\u00a0'):
        text = text.replace(ch, '')
    return text.strip()


def _find_user_for_provider_login(login_id):
    normalized = _normalize_login_id(login_id)
    if not normalized:
        return None

    user_obj = User.objects.filter(email__iexact=normalized).first()
    if user_obj is None:
        user_obj = User.objects.filter(username__iexact=normalized).first()
    if user_obj is not None:
        return user_obj

    lowered = normalized.lower()
    user_obj = User.objects.extra(
        where=["LOWER(TRIM(email)) = %s OR LOWER(TRIM(username)) = %s"],
        params=[lowered, lowered],
    ).first()
    if user_obj is not None:
        return user_obj

    if '@' in lowered:
        local_part = lowered.split('@', 1)[0].strip()
        if local_part:
            return User.objects.filter(username__iexact=local_part).first()

    return None


# =========================
# Authentication Views
# =========================

def provider_login(request):
    """Provider Login"""
    if request.user.is_authenticated:
        if hasattr(request.user, 'service_provider'):
            return redirect('provider:dashboard')
        messages.info(request, "Your account is not a provider yet. Complete provider registration.")
        return redirect('provider:register')
    
    if request.method == 'POST':
        login_id = request.POST.get('login_id') or request.POST.get('email') or ''
        password = request.POST.get('password', '')
        
        # Find user by email or username
        user_obj = _find_user_for_provider_login(login_id)
        if user_obj is None:
            messages.error(request, "Service Provider account not found.")
            return redirect('provider:login')
        
        # Check if user has service provider profile
        if _ensure_provider_profile(user_obj) is None:
            messages.error(request, "This account is not registered as a Service Provider.")
            return redirect('provider:login')
        # Authenticate with username and password
        user = authenticate(request, username=user_obj.username, password=password)
        if user is not None:
            if not user.is_active:
                messages.error(request, "This account is inactive. Please contact support.")
                return redirect('provider:login')
            login(request, user)
            messages.success(request, f"Welcome back, {user.first_name or 'Provider'}!")
            return redirect('provider:dashboard')
        else:
            messages.error(request, "Invalid email or password.")
            return redirect('provider:login')
    
    return render(request, 'provider/login_register.html', {'tab': 'login'})


def provider_register(request):
    """Provider Registration"""
    if request.user.is_authenticated:
        if hasattr(request.user, 'service_provider'):
            return redirect('provider:dashboard')
        if request.method == 'POST':
            provider_type = request.POST.get('provider_type', 'individual')
            business_name = request.POST.get('business_name', '')
            phone = request.POST.get('phone')
            city = request.POST.get('city', '')
            address = request.POST.get('address', '')

            try:
                provider_profile = ServiceProvider.objects.create(
                    user=request.user,
                    phone=phone,
                    provider_type=provider_type,
                    business_name=business_name,
                    city=city,
                    address=address
                )
                _sync_core_provider(request.user, provider_profile)
                messages.success(request, "Provider profile created successfully!")
                return redirect('provider:kyc')
            except Exception as e:
                messages.error(request, f"Error creating provider profile: {str(e)}")

        return render(request, 'provider/login_register.html', {'tab': 'register'})
    
    if request.method == 'POST':
        full_name = request.POST.get('full_name', '')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        password = request.POST.get('password')
        confirm_password = request.POST.get('confirm_password')
        provider_type = request.POST.get('provider_type', 'individual')
        business_name = request.POST.get('business_name', '')
        city = request.POST.get('city', '')
        address = request.POST.get('address', '')
        
        # Validation
        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return redirect('provider:register')
        
        if User.objects.filter(email=email).exists():
            messages.error(request, "Email already registered.")
            return redirect('provider:register')
        
        if len(password) < 8:
            messages.error(request, "Password must be at least 8 characters long.")
            return redirect('provider:register')
        
        try:
            # Create User
            username = email.split('@')[0]
            base_username = username
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f"{base_username}{counter}"
                counter += 1
            
            first_name = full_name.split(' ')[0] if ' ' in full_name else full_name
            last_name = ' '.join(full_name.split(' ')[1:]) if ' ' in full_name else ''
            
            user = User.objects.create_user(username=username, email=email, password=password)
            user.first_name = first_name
            user.last_name = last_name
            user.save()
            
            # Create Service Provider Profile
            provider_profile = ServiceProvider.objects.create(
                user=user,
                phone=phone,
                provider_type=provider_type,
                business_name=business_name,
                city=city,
                address=address
            )

            # Keep the core provider profile in sync for user-facing availability and booking flows.
            _sync_core_provider(user, provider_profile)
            
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, "Service Provider account created successfully!")
            return redirect('provider:kyc')
            
        except Exception as e:
            messages.error(request, f"Error creating account: {str(e)}")
    
    return render(request, 'provider/login_register.html', {'tab': 'register'})


def provider_password_reset(request):
    """Provider password reset page"""
    if request.method == 'POST':
        login_id = _normalize_login_id(request.POST.get('email') or request.POST.get('login_id') or '')
        new_password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if not login_id:
            messages.error(request, "Email or username is required.")
            return render(request, 'provider/password_reset.html')

        user = _find_user_for_provider_login(login_id)
        if user is None or _ensure_provider_profile(user) is None:
            messages.error(request, "No service provider account found with this email/username.")
            return render(request, 'provider/password_reset.html')

        if new_password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return render(request, 'provider/password_reset.html')

        if len(new_password) < 8:
            messages.error(request, "Password must be at least 8 characters long.")
            return render(request, 'provider/password_reset.html')

        user.set_password(new_password)
        user.save(update_fields=['password'])
        messages.success(request, "Password reset successful. Please log in with your new password.")
        return redirect('provider:login')

    return render(request, 'provider/password_reset.html')


def provider_logout(request):
    """Provider Logout"""
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect('home')


# =========================
# Dashboard & Profile Views
# =========================

@login_required(login_url='provider:login')
def dashboard(request):
    """Provider Dashboard"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:kyc')
    
    stats = _provider_booking_stats(request.user)
    profile_status = _provider_profile_status(provider)
    total_bookings = stats['total_bookings']
    completed_bookings = stats['completed_bookings']
    active_bookings = stats['active_bookings']
    total_earnings = stats['total_earnings']
    average_rating = getattr(provider, 'average_rating', 0)
    
    context = {
        'provider': provider,
        'total_bookings': total_bookings,
        'completed_bookings': completed_bookings,
        # Template uses `completed_jobs` in some places — keep alias for compatibility
        'completed_jobs': completed_bookings,
        'active_bookings': active_bookings,
        'total_earnings': total_earnings,
        'average_rating': average_rating,
        'service_count': profile_status['service_count'],
        'profile_completion': profile_status['completion_percent'],
    }
    return render(request, 'provider/dashboard.html', context)


@login_required(login_url='provider:login')
def api_dashboard_stats(request):
    provider = get_object_or_404(ServiceProvider, user=request.user)
    stats = _provider_booking_stats(request.user)
    profile_status = _provider_profile_status(provider)
    return JsonResponse({
        'success': True,
        'stats': {
            'total_bookings': stats['total_bookings'],
            'completed_bookings': stats['completed_bookings'],
            'active_bookings': stats['active_bookings'],
            'total_earnings': float(stats['total_earnings'] or 0),
            'is_verified': bool(provider.is_verified),
            'verification_status': provider.verification_status,
            'service_count': profile_status['service_count'],
            'profile_completion': profile_status['completion_percent'],
        }
    })


def _provider_notification_seen_at(request):
    raw = request.session.get('provider_dashboard_notifications_seen_at')
    if not raw:
        return None
    dt = parse_datetime(raw)
    if dt is None:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _build_provider_notifications(provider):
    items = []

    if Booking is not None:
        bookings = Booking.objects.filter(provider__user=provider.user).select_related('customer', 'service').order_by('-updated_at')[:30]
        for booking in bookings:
            event_dt = booking.updated_at or booking.created_at or timezone.now()
            status = booking.status
            status_display = booking.get_status_display() if hasattr(booking, 'get_status_display') else str(status).title()
            payment_meta = _extract_booking_payment_meta(getattr(booking, 'notes', ''))
            payment_method = (payment_meta.get('method') or 'cash').lower()
            payment_status = (payment_meta.get('status') or 'pending').lower()

            icon = 'fa-calendar-check'
            icon_bg = 'bg-blue-50 text-blue-600'
            title = f"Booking {status_display}"
            if status == 'completed':
                icon = 'fa-circle-check'
                icon_bg = 'bg-green-50 text-green-600'
            elif status in {'cancelled', 'rejected'}:
                icon = 'fa-circle-xmark'
                icon_bg = 'bg-red-50 text-red-600'
            elif status == 'pending':
                icon = 'fa-hourglass-start'
                icon_bg = 'bg-amber-50 text-amber-600'
                title = 'New booking request'
            elif status == 'in_progress':
                icon = 'fa-screwdriver-wrench'
                icon_bg = 'bg-indigo-50 text-indigo-600'

            items.append({
                'id': f'booking-{booking.id}-{int(event_dt.timestamp())}',
                'title': title,
                'message': f"{booking.customer.username} - {booking.service.title}",
                'category': 'bookings',
                'created_at_dt': event_dt,
                'created_at': event_dt.isoformat(),
                'action_url': reverse('provider:dashboard'),
                'icon': icon,
                'icon_bg_class': icon_bg,
            })

            if payment_method != 'cash' and payment_status == 'paid':
                items.append({
                    'id': f'payment-{booking.id}-{int(event_dt.timestamp())}',
                    'title': 'Customer payment received',
                    'message': f"{booking.customer.username} paid for {booking.service.title}.",
                    'category': 'payments',
                    'created_at_dt': event_dt,
                    'created_at': event_dt.isoformat(),
                    'action_url': reverse('provider:booking_list'),
                    'icon': 'fa-money-bill-wave',
                    'icon_bg_class': 'bg-emerald-50 text-emerald-600',
                })

    if provider.verification_status in {'approved', 'rejected', 'suspended'}:
        verification_dt = provider.verification_date or provider.updated_at or provider.created_at or timezone.now()
        status_display = provider.get_verification_status_display()
        items.append({
            'id': f'kyc-{provider.id}-{provider.verification_status}',
            'title': f'KYC {status_display}',
            'message': 'Your account verification status has been updated.',
            'category': 'kyc',
            'created_at_dt': verification_dt,
            'created_at': verification_dt.isoformat(),
            'action_url': reverse('provider:kyc'),
            'icon': 'fa-shield-halved',
            'icon_bg_class': 'bg-emerald-50 text-emerald-600' if provider.verification_status == 'approved' else 'bg-red-50 text-red-600',
        })

    core_provider = CoreServiceProvider.objects.filter(user=provider.user).first()
    if core_provider and core_provider.is_verified and not provider.is_verified:
        event_dt = core_provider.created_at or timezone.now()
        items.append({
            'id': f'kyc-core-{provider.id}',
            'title': 'KYC Approved',
            'message': 'Admin approved your KYC. You can now receive customer orders.',
            'category': 'kyc',
            'created_at_dt': event_dt,
            'created_at': event_dt.isoformat(),
            'action_url': reverse('provider:dashboard'),
            'icon': 'fa-circle-check',
            'icon_bg_class': 'bg-emerald-50 text-emerald-600',
        })

    items.sort(key=lambda row: row['created_at_dt'], reverse=True)
    return items


@login_required(login_url='provider:login')
def api_provider_notification_summary(request):
    provider = get_object_or_404(ServiceProvider, user=request.user)
    seen_at = _provider_notification_seen_at(request)
    notifications = _build_provider_notifications(provider)

    unread_count = 0
    payload = []
    for item in notifications[:20]:
        row = dict(item)
        created_at_dt = row.pop('created_at_dt')
        row['is_read'] = bool(seen_at and created_at_dt <= seen_at)
        if not row['is_read']:
            unread_count += 1
        payload.append(row)

    return JsonResponse({
        'success': True,
        'count': len(payload),
        'unread_count': unread_count,
        'notifications': payload,
    })


@login_required(login_url='provider:login')
@require_POST
def api_mark_provider_notifications_read(request):
    request.session['provider_dashboard_notifications_seen_at'] = timezone.now().isoformat()
    request.session.modified = True
    return JsonResponse({'success': True})


@login_required(login_url='provider:login')
def kyc_verification(request):
    """KYC Verification Page"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:dashboard')

    def latest_doc(doc_type):
        return provider.documents.filter(document_type=doc_type).order_by('-upload_date').first()

    def save_or_replace_doc(doc_type, file_obj, doc_number=''):
        if not file_obj:
            return
        existing = latest_doc(doc_type)
        if existing:
            if existing.document_file:
                existing.document_file.delete(save=False)
            existing.document_file = file_obj
            existing.document_number = doc_number or ''
            existing.is_verified = False
            existing.save(update_fields=['document_file', 'document_number', 'is_verified'])
            provider.documents.filter(document_type=doc_type).exclude(id=existing.id).delete()
            return
        ProviderDocument.objects.create(
            provider=provider,
            document_type=doc_type,
            document_file=file_obj,
            document_number=doc_number or '',
            is_verified=False,
        )
    
    if request.method == 'POST':
        aadhar = (request.POST.get('aadhar_number') or '').strip()
        pan = (request.POST.get('pan_number') or '').strip().upper()
        bank_holder = (request.POST.get('bank_account_holder') or '').strip()
        bank_account = (request.POST.get('bank_account_number') or '').strip()
        bank_ifsc = (request.POST.get('bank_ifsc_code') or '').strip().upper()

        aadhar_doc = request.FILES.get('aadhar_document')
        pan_doc = request.FILES.get('pan_document')
        selfie_doc = request.FILES.get('selfie_document')
        selfie_capture_source = (request.POST.get('selfie_capture_source') or '').strip()

        existing_aadhar_doc = latest_doc('aadhar')
        existing_pan_doc = latest_doc('pan')

        if not aadhar.isdigit() or len(aadhar) != 12:
            messages.error(request, "Enter a valid 12-digit Aadhaar number.")
            return redirect('provider:kyc')
        if len(pan) != 10:
            messages.error(request, "Enter a valid 10-character PAN number.")
            return redirect('provider:kyc')
        if existing_aadhar_doc is None and not aadhar_doc:
            messages.error(request, "Aadhaar document photo is mandatory.")
            return redirect('provider:kyc')
        if existing_pan_doc is None and not pan_doc:
            messages.error(request, "PAN document photo is mandatory.")
            return redirect('provider:kyc')
        # Enforce fresh live selfie capture for each KYC submission.
        if not selfie_doc:
            messages.error(request, "Live selfie capture is mandatory before submit.")
            return redirect('provider:kyc')
        if selfie_capture_source != 'live_camera':
            messages.error(request, "Only live camera selfie is allowed.")
            return redirect('provider:kyc')
        if not str(getattr(selfie_doc, 'content_type', '')).startswith('image/'):
            messages.error(request, "Invalid selfie file. Capture selfie again from live camera.")
            return redirect('provider:kyc')

        provider.aadhar_number = aadhar
        provider.pan_number = pan
        provider.aadhar_verified = False
        provider.pan_verified = False
        provider.bank_account_holder = bank_holder
        provider.bank_account_number = bank_account
        provider.bank_ifsc_code = bank_ifsc
        provider.is_verified = False
        provider.verification_status = 'pending'
        provider.save(update_fields=[
            'aadhar_number',
            'pan_number',
            'aadhar_verified',
            'pan_verified',
            'bank_account_holder',
            'bank_account_number',
            'bank_ifsc_code',
            'is_verified',
            'verification_status',
            'updated_at',
        ])

        save_or_replace_doc('aadhar', aadhar_doc, doc_number=aadhar)
        save_or_replace_doc('pan', pan_doc, doc_number=pan)
        save_or_replace_doc('selfie', selfie_doc)

        messages.success(request, "KYC details and documents submitted successfully. Admin will review and verify.")
        return redirect('provider:kyc')

    context = {
        'provider': provider,
        'aadhar_doc': latest_doc('aadhar'),
        'pan_doc': latest_doc('pan'),
        'selfie_doc': latest_doc('selfie'),
    }
    return render(request, 'provider/kyc.html', context)


@login_required(login_url='provider:login')
def profile(request):
    """Provider Profile"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:kyc')
    
    services = provider.services.all()
    documents = provider.documents.all()
    
    context = {
        'provider': provider,
        'services': services,
        'documents': documents,
    }
    return render(request, 'provider/profile.html', context)


@login_required(login_url='provider:login')
def profile_edit(request):
    """Edit Provider Profile"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:kyc')
    
    if request.method == 'POST':
        business_name = request.POST.get('business_name')
        phone = request.POST.get('phone')
        bio = request.POST.get('bio')
        hourly_rate = request.POST.get('hourly_rate')
        experience = request.POST.get('years_of_experience')
        
        provider.business_name = business_name
        provider.phone = phone
        provider.bio = bio
        provider.hourly_rate = hourly_rate or 0
        provider.years_of_experience = experience or 0
        
        if 'avatar' in request.FILES:
            provider.avatar = request.FILES['avatar']
        
        provider.save()
        _sync_core_provider(request.user, provider)
        messages.success(request, "Profile updated successfully!")
        return redirect('provider:profile')
    
    context = {'provider': provider}
    return render(request, 'provider/edit_profile.html', context)


@login_required
def services_list(request):
    """Manage Services"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:kyc')
    
    services = provider.services.all()
    context = {'provider': provider, 'services': services}
    return render(request, 'provider/services_list.html', context)


@login_required(login_url='provider:login')
def add_service(request):
    """Add New Service"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:kyc')
    
    if request.method == 'POST':
        service_name = request.POST.get('service_name')
        description = request.POST.get('description')
        category = request.POST.get('category')
        price = request.POST.get('price')
        duration = request.POST.get('duration')
        
        ProviderService.objects.create(
            provider=provider,
            service_name=service_name,
            description=description,
            category=category,
            price=price,
            duration=duration
        )

        core_provider = _sync_core_provider(request.user, provider)
        core_category = _resolve_core_category(category)
        base_slug = slugify(service_name) or f"service-{provider.id}"
        candidate_slug = base_slug
        suffix = 1
        while CoreService.objects.filter(slug=candidate_slug).exists():
            candidate_slug = f"{base_slug}-{suffix}"
            suffix += 1
        CoreService.objects.create(
            title=service_name,
            slug=candidate_slug,
            description=description or service_name,
            category=core_category,
            provider=core_provider,
            base_price=price or 0,
            duration_minutes=duration or 60,
            is_active=True,
            is_available=True,
        )
        messages.success(request, "Service added successfully!")
        return redirect('provider:services')
    
    context = {'provider': provider}
    return render(request, 'provider/add_service.html', context)


@login_required(login_url='provider:login')
def earnings(request):
    """Provider Earnings"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:kyc')
    
    stats = _provider_booking_stats(request.user)
    provider.total_earnings = stats['total_earnings']
    provider.wallet_balance = stats['total_earnings']
    provider.completed_bookings = stats['completed_bookings']
    provider.save(update_fields=['total_earnings', 'wallet_balance', 'completed_bookings', 'updated_at'])

    context = {
        'provider': provider,
        'total_earnings': stats['total_earnings'],
        'wallet_balance': stats['total_earnings'],
        'completed_bookings': stats['completed_bookings'],
    }
    return render(request, 'provider/earnings.html', context)


@login_required(login_url='provider:login')
def settings(request):
    """Provider Settings"""
    try:
        provider = request.user.service_provider
    except ServiceProvider.DoesNotExist:
        return redirect('provider:kyc')
    
    if request.method == 'POST':
        availability_status = request.POST.get('availability_status')
        provider.availability_status = availability_status
        provider.save()

        _sync_core_provider(request.user, provider)

        messages.success(request, "Settings updated!")
        return redirect('provider:settings')
    
    context = {'provider': provider}
    return render(request, 'provider/settings.html', context)


@login_required(login_url='provider:login')
def api_availability_status(request):
    """Update provider availability asynchronously and sync with core provider profile."""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'POST required'}, status=405)

    provider = get_object_or_404(ServiceProvider, user=request.user)
    availability_status = (request.POST.get('availability_status') or '').strip()
    valid = {'available', 'busy', 'offline'}
    if availability_status not in valid:
        return JsonResponse({'success': False, 'error': 'Invalid availability status.'}, status=400)

    provider.availability_status = availability_status
    provider.save(update_fields=['availability_status', 'updated_at'])

    _sync_core_provider(request.user, provider)

    return JsonResponse({
        'success': True,
        'availability_status': availability_status,
        'is_available': availability_status == 'available',
    })


@login_required(login_url='provider:login')
def kyc_upload(request):
    """KYC Document Upload"""
    provider = get_object_or_404(ServiceProvider, user=request.user)
    
    if request.method == 'POST' and request.FILES.get('document'):
        doc_type = request.POST.get('document_type')
        document_file = request.FILES.get('document')
        
        ProviderDocument.objects.create(
            provider=provider,
            document_type=doc_type,
            document_file=document_file
        )
        messages.success(request, "Document uploaded successfully! Our team will review it.")
        
    documents = provider.documents.all()
    return render(request, 'provider/kyc.html', {'provider': provider, 'documents': documents})


@login_required(login_url='provider:login')
def profile_settings(request):
    """Provider Profile & Availability Settings"""
    provider = get_object_or_404(ServiceProvider, user=request.user)
    
    if request.method == 'POST':
        provider.business_name = request.POST.get('business_name')
        provider.description = request.POST.get('description')
        provider.address = request.POST.get('address')
        provider.skill_tags = request.POST.get('skill_tags')
        
        # Simple working hours save (could be more complex)
        # For now just toggle is_available
        provider.is_available = 'is_available' in request.POST
        
        provider.save()
        messages.success(request, "Settings updated successfully!")
        
    return render(request, 'provider/settings.html', {'provider': provider})


@login_required(login_url='provider:login')
def booking_list(request):
    """List all bookings for the provider"""
    provider_profile = get_object_or_404(ServiceProvider, user=request.user)
    core_provider = CoreServiceProvider.objects.filter(user=request.user).first()
    if core_provider is None:
        core_provider = _sync_core_provider(request.user, provider_profile)
    if not _provider_is_admin_approved(provider_profile, core_provider):
        messages.info(request, "Bookings become available only after admin approves your KYC.")
        return render(request, 'provider/booking_list.html', {
            'provider': provider_profile,
            'bookings': [],
        })
    
    # Handle case where Booking model might not be available yet
    if Booking is None or core_provider is None:
        bookings = []
    else:
        bookings = Booking.objects.filter(provider=core_provider).order_by('-created_at')
    
    return render(request, 'provider/booking_list.html', {
        'provider': provider_profile,
        'bookings': bookings
    })


@login_required(login_url='provider:login')
def update_booking_status(request, booking_id):
    """Accept or Reject a booking"""
    if Booking is None:
        messages.error(request, "Booking system is not available yet.")
        return redirect('provider:dashboard')
    
    provider_profile = get_object_or_404(ServiceProvider, user=request.user)
    core_provider = CoreServiceProvider.objects.filter(user=request.user).first()
    if core_provider is None:
        core_provider = _sync_core_provider(request.user, provider_profile)
    if not _provider_is_admin_approved(provider_profile, core_provider):
        messages.error(request, "Admin approval is required before you can work on customer bookings.")
        return redirect('provider:booking_list')
    if core_provider is None:
        messages.error(request, "Provider profile sync failed. Please try again.")
        return redirect('provider:booking_list')
    booking = get_object_or_404(Booking, id=booking_id, provider=core_provider)
    
    if request.method == 'POST':
        new_status = request.POST.get('status')
        if new_status in ['accepted', 'rejected', 'in_progress', 'completed', 'cancelled']:
            booking.status = new_status
            if new_status == 'completed':
                from django.utils import timezone
                booking.completed_at = timezone.now()
            
            booking.save()
            messages.success(request, f"Booking #{booking.id} updated to {new_status}.")
            
    return redirect('provider:booking_list')


@login_required(login_url='provider:login')
def api_provider_bookings(request):
    """Realtime bookings list for provider panel."""
    provider_profile = get_object_or_404(ServiceProvider, user=request.user)
    core_provider = CoreServiceProvider.objects.filter(user=request.user).first()
    if core_provider is None:
        core_provider = _sync_core_provider(request.user, provider_profile)
    if not _provider_is_admin_approved(provider_profile, core_provider):
        return JsonResponse({
            'success': True,
            'bookings': [],
            'count': 0,
            'message': 'Bookings become available only after admin approves your KYC.',
        })
    if Booking is None:
        return JsonResponse({'success': True, 'bookings': [], 'count': 0})
    if core_provider is None:
        return JsonResponse({'success': True, 'bookings': [], 'count': 0})

    status_filter = (request.GET.get('status') or 'all').strip().lower()
    qs = Booking.objects.filter(provider=core_provider).select_related('customer', 'service').order_by('-created_at')
    if status_filter in {'pending', 'accepted', 'in_progress', 'completed', 'cancelled', 'rejected'}:
        qs = qs.filter(status=status_filter)

    rows = []
    for booking in qs[:100]:
        customer_name = booking.customer.get_full_name() or booking.customer.username
        payment_meta = _extract_booking_payment_meta(getattr(booking, 'notes', ''))
        payment_method = (payment_meta.get('method') or 'cash').lower()
        payment_status = (payment_meta.get('status') or 'pending').lower()
        payment_captured = _is_payment_captured_for_provider(booking)
        rows.append({
            'id': booking.id,
            'customer_name': customer_name,
            'customer_email': booking.customer.email,
            'service_title': booking.service.title if hasattr(booking, 'service') and booking.service else 'Service',
            'address': booking.address or '',
            'notes': booking.notes or '',
            'created_at': booking.created_at.isoformat() if booking.created_at else '',
            'booking_date': booking.booking_date.isoformat() if booking.booking_date else '',
            'booking_time': booking.booking_time.strftime('%H:%M') if booking.booking_time else '',
            'total_amount': float(booking.total_amount or 0),
            'status': booking.status,
            'status_display': booking.get_status_display(),
            'payment_method': payment_method.replace('_', ' ').title(),
            'payment_status': payment_status.title(),
            'payment_captured': payment_captured,
            'can_accept': booking.status == 'pending',
            'can_reject': booking.status == 'pending',
            'can_cancel': booking.status in {'pending', 'accepted', 'in_progress'},
            'can_complete': booking.status in {'accepted', 'in_progress'} and (payment_method == 'cash' or payment_captured),
        })

    return JsonResponse({
        'success': True,
        'bookings': rows,
        'count': len(rows),
        'server_time': timezone.now().isoformat(),
    })


@login_required(login_url='provider:login')
@require_POST
def api_update_booking_status(request, booking_id):
    """Realtime status update (accept/cancel) for provider."""
    provider_profile = get_object_or_404(ServiceProvider, user=request.user)
    core_provider = CoreServiceProvider.objects.filter(user=request.user).first()
    if core_provider is None:
        core_provider = _sync_core_provider(request.user, provider_profile)
    if not _provider_is_admin_approved(provider_profile, core_provider):
        return JsonResponse({'success': False, 'error': 'Admin approval is required before you can work on customer bookings.'}, status=403)
    if core_provider is None:
        return JsonResponse({'success': False, 'error': 'Provider profile sync failed.'}, status=400)
    if Booking is None:
        return JsonResponse({'success': False, 'error': 'Booking system unavailable.'}, status=400)

    booking = get_object_or_404(Booking, id=booking_id, provider=core_provider)
    new_status = (request.POST.get('status') or '').strip().lower()
    if new_status not in {'accepted', 'rejected', 'cancelled', 'completed'}:
        return JsonResponse({'success': False, 'error': 'Invalid status update.'}, status=400)

    if new_status == 'accepted' and booking.status != 'pending':
        return JsonResponse({'success': False, 'error': 'Only pending bookings can be accepted.'}, status=400)
    if new_status == 'rejected' and booking.status != 'pending':
        return JsonResponse({'success': False, 'error': 'Only pending bookings can be rejected.'}, status=400)
    if new_status == 'cancelled' and booking.status not in {'pending', 'accepted', 'in_progress'}:
        return JsonResponse({'success': False, 'error': 'This booking cannot be cancelled.'}, status=400)
    if new_status == 'completed':
        if booking.status not in {'accepted', 'in_progress'}:
            return JsonResponse({'success': False, 'error': 'Only accepted or in-progress bookings can be completed.'}, status=400)
        payment_meta = _extract_booking_payment_meta(getattr(booking, 'notes', ''))
        payment_method = (payment_meta.get('method') or 'cash').lower()
        if payment_method != 'cash' and not _is_payment_captured_for_provider(booking):
            return JsonResponse({'success': False, 'error': 'Payment is not completed yet.'}, status=400)
    if new_status == 'cancelled':
        cancel_reason = (request.POST.get('cancel_reason') or '').strip()
        cancel_note = (request.POST.get('cancel_note') or '').strip()
        if not cancel_reason:
            return JsonResponse({'success': False, 'error': 'Please select a cancellation reason.'}, status=400)
        cancel_text = f"Provider cancellation reason: {cancel_reason}"
        if cancel_note:
            cancel_text = f"{cancel_text}\nProvider note: {cancel_note}"
        booking.notes = f"{booking.notes}\n{cancel_text}".strip() if booking.notes else cancel_text
    if new_status == 'rejected':
        reject_reason = (request.POST.get('reject_reason') or '').strip()
        reject_note = (request.POST.get('reject_note') or '').strip()
        if not reject_reason:
            return JsonResponse({'success': False, 'error': 'Please select a rejection reason.'}, status=400)
        reject_text = f"Provider rejected request: {reject_reason}"
        if reject_note:
            reject_text = f"{reject_text}\nProvider note: {reject_note}"
        booking.notes = f"{booking.notes}\n{reject_text}".strip() if booking.notes else reject_text

    booking.status = new_status
    if new_status == 'completed':
        booking.completed_at = timezone.now()
    if new_status in {'cancelled', 'rejected'}:
        booking.save(update_fields=['status', 'notes', 'updated_at'])
    elif new_status == 'completed':
        booking.save(update_fields=['status', 'completed_at', 'updated_at'])
        provider_profile.completed_bookings = Booking.objects.filter(provider=core_provider, status='completed').count()
        provider_profile.total_bookings = Booking.objects.filter(provider=core_provider).count()
        provider_profile.total_earnings = _provider_booking_stats(request.user)['total_earnings']
        provider_profile.wallet_balance = provider_profile.total_earnings
        provider_profile.save(update_fields=['completed_bookings', 'total_bookings', 'total_earnings', 'wallet_balance', 'updated_at'])
        core_provider.completed_jobs = provider_profile.completed_bookings
        core_provider.save(update_fields=['completed_jobs', 'updated_at'])
    else:
        booking.save(update_fields=['status', 'updated_at'])

    return JsonResponse({
        'success': True,
        'booking': {
            'id': booking.id,
            'status': booking.status,
            'status_display': booking.get_status_display(),
        }
    })


@login_required(login_url='provider:login')
def earnings_view(request):
    """Financial tracking for providers"""
    provider = get_object_or_404(ServiceProvider, user=request.user)
    
    if Booking is None:
        completed_bookings = []
        total_earnings = 0
    else:
        completed_bookings = Booking.objects.filter(provider=provider, status='completed')
        total_earnings = completed_bookings.aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    
    return render(request, 'provider/earnings.html', {
        'provider': provider,
        'bookings': completed_bookings,
        'total_earnings': total_earnings
    })


@login_required(login_url='provider:login')
def reviews_list(request):
    """Reputation management for providers"""
    provider = get_object_or_404(ServiceProvider, user=request.user)
    core_provider = CoreServiceProvider.objects.filter(user=request.user).first()
    if core_provider is None:
        core_provider = _sync_core_provider(request.user, provider)

    reviews = CoreReview.objects.none()
    average_rating = 0
    total_reviews = 0
    distribution = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}

    if core_provider is not None:
        reviews = CoreReview.objects.filter(provider=core_provider).select_related('customer', 'booking__service').order_by('-created_at')
        total_reviews = reviews.count()
        if total_reviews:
            average_rating = round(float(reviews.aggregate(avg=Avg('rating')).get('avg') or 0), 1)
            rating_buckets = reviews.values('rating').annotate(count=Count('id'))
            for row in rating_buckets:
                rating_value = int(row.get('rating') or 0)
                count = int(row.get('count') or 0)
                if rating_value in distribution:
                    distribution[rating_value] = count

    distribution_rows = []
    for rating in [5, 4, 3, 2, 1]:
        count = distribution.get(rating, 0)
        percent = round((count * 100 / total_reviews), 1) if total_reviews else 0
        distribution_rows.append({
            'rating': rating,
            'count': count,
            'percent': percent,
        })

    return render(request, 'provider/reviews_list.html', {
        'provider': provider,
        'reviews': reviews,
        'average_rating': average_rating,
        'total_reviews': total_reviews,
        'distribution_rows': distribution_rows,
    })
