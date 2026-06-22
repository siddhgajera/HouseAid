"""
User/Accounts Views - Stub implementations for template compatibility
"""
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST
from django.db.models import Count, Q, Avg
from django.db import IntegrityError
from django.utils.text import slugify

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.contrib import messages
from .models import Profile, Address, UserSettings
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_exempt
from apps.core.models import Review as ProviderReview
from apps.core.provider_approval import approved_core_provider_q
try:
    from apps.provider.models import ServiceProvider as ProviderProfile
except Exception:
    ProviderProfile = None


def _normalize_login_id(value):
    """Normalize user-supplied login IDs to avoid hidden-char mismatches."""
    text = (value or '').strip()
    # Remove common invisible chars that can come from copy/paste or autofill.
    for ch in ('\u200b', '\u200c', '\u200d', '\ufeff', '\u00a0'):
        text = text.replace(ch, '')
    return text.strip()


def _find_user_for_login(login_id):
    normalized = _normalize_login_id(login_id)
    if not normalized:
        return None

    # 1) Exact email/username lookup (case-insensitive)
    user_obj = User.objects.filter(email__iexact=normalized).first()
    if user_obj is None:
        user_obj = User.objects.filter(username__iexact=normalized).first()
    if user_obj is not None:
        return user_obj

    lowered = normalized.lower()

    # 2) Trim/lower fallback in case data contains accidental whitespace.
    user_obj = User.objects.extra(
        where=["LOWER(TRIM(email)) = %s OR LOWER(TRIM(username)) = %s"],
        params=[lowered, lowered],
    ).first()
    if user_obj is not None:
        return user_obj

    # 3) If user entered an email, also try local-part as username.
    if '@' in lowered:
        local_part = lowered.split('@', 1)[0].strip()
        if local_part:
            return User.objects.filter(username__iexact=local_part).first()

    return None


def _sync_provider_services_to_core():
    """
    Backfill/sync provider-app services into core services so user booking APIs
    can always show providers and services.
    """
    try:
        from apps.provider.models import ServiceProvider as ProviderProfile, ProviderService
        from apps.core.models import ServiceProvider as CoreProvider, Service as CoreService, Category as CoreCategory
    except Exception:
        return

    provider_profiles = ProviderProfile.objects.select_related('user').all()
    for profile in provider_profiles:
        CoreProvider.objects.update_or_create(
            user=profile.user,
            defaults={
                'business_name': profile.business_name or profile.user.get_full_name() or profile.user.username,
                'description': profile.bio or '',
                'phone': profile.phone or '',
                'address': profile.address or '',
                'is_available': profile.availability_status == 'available',
                'is_verified': bool(profile.is_verified),
                'rating': profile.average_rating or 0,
                'review_count': profile.total_reviews or 0,
                'completed_jobs': profile.completed_bookings or 0,
            },
        )

    provider_services = ProviderService.objects.select_related('provider', 'provider__user').filter(is_active=True)
    for item in provider_services:
        core_provider = CoreProvider.objects.filter(user=item.provider.user).first()
        if not core_provider:
            continue

        category_name = (item.category or 'General').strip() or 'General'
        category = CoreCategory.objects.filter(name__iexact=category_name).first()
        if not category:
            base_slug = slugify(category_name) or 'general'
            try:
                category = CoreCategory.objects.create(
                    name=category_name,
                    slug=base_slug,
                    icon='fas fa-tools',
                    description=f"{category_name} services",
                    is_active=True,
                )
            except IntegrityError:
                category = CoreCategory.objects.filter(name__iexact=category_name).first()
                if not category:
                    category = CoreCategory.objects.filter(slug=base_slug).first()
                if not category:
                    category = CoreCategory.objects.create(
                        name=category_name,
                        slug=f"{base_slug}-{int(timezone.now().timestamp())}",
                        icon='fas fa-tools',
                        description=f"{category_name} services",
                        is_active=True,
                    )

        existing = CoreService.objects.filter(
            provider=core_provider,
            category=category,
            title=item.service_name,
        ).first()

        if existing:
            existing.description = item.description or existing.description
            existing.base_price = item.price
            existing.duration_minutes = item.duration or existing.duration_minutes
            existing.is_active = bool(item.is_active)
            existing.is_available = True
            existing.save(update_fields=['description', 'base_price', 'duration_minutes', 'is_active', 'is_available', 'updated_at'])
            continue

        base_slug = slugify(item.service_name) or f"service-{core_provider.id}"
        unique_slug = f"{base_slug}-{core_provider.id}-{item.id}"
        try:
            CoreService.objects.create(
                title=item.service_name,
                slug=unique_slug,
                description=item.description or item.service_name,
                category=category,
                provider=core_provider,
                base_price=item.price or 0,
                duration_minutes=item.duration or 60,
                is_active=True,
                is_available=True,
            )
        except IntegrityError:
            fallback = CoreService.objects.filter(
                provider=core_provider,
                category=category,
                title=item.service_name,
            ).first()
            if fallback:
                fallback.description = item.description or fallback.description
                fallback.base_price = item.price
                fallback.duration_minutes = item.duration or fallback.duration_minutes
                fallback.is_active = bool(item.is_active)
                fallback.is_available = True
                fallback.save(update_fields=['description', 'base_price', 'duration_minutes', 'is_active', 'is_available', 'updated_at'])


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


def _can_download_booking_receipt(booking, payment_meta):
    method = (payment_meta.get('method') or 'cash').lower()
    status = (payment_meta.get('status') or 'pending').lower()
    if method == 'cash':
        return booking.status == 'completed'
    return booking.status in {'accepted', 'in_progress', 'completed'} and status == 'paid'


def login_view(request):
    """Login page"""
    if request.method == 'POST':
        login_id = request.POST.get('email') or request.POST.get('login_id') or ''
        password = request.POST.get('password', '')
        
        # Accept login with either email or username.
        user_obj = _find_user_for_login(login_id)

        if user_obj is None:
            messages.error(request, "Account not found with this email/username.")
            return render(request, 'users/login_register.html', {'tab': 'login'})

        if not user_obj.has_usable_password():
            messages.error(
                request,
                "This account does not have a password set yet. Please use Google login or contact support to reset access.",
            )
            return render(request, 'users/login_register.html', {'tab': 'login'})

        user = authenticate(request, username=user_obj.username, password=password)
        if user is not None:
            if not user.is_active:
                messages.error(request, "This account is inactive. Please contact support.")
                return render(request, 'users/login_register.html', {'tab': 'login'})
            login(request, user)
            messages.success(request, f"Welcome back, {user.first_name or user.username}!")
            if user.is_staff:
                return redirect('admin_dashboard:dashboard')
            return redirect('users:dashboard')
        else:
            messages.error(request, "Invalid password.")
            
    return render(request, 'users/login_register.html', {'tab': 'login'})


def register_view(request):
    """Register page"""
    if request.method == 'POST':
        full_name = request.POST.get('full_name', '')
        email = (request.POST.get('email') or '').strip()
        phone = request.POST.get('phone')
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if not email:
            messages.error(request, "Email is required.")
            return redirect('users:register')

        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return redirect('users:register')

        if len(password) < 8:
            messages.error(request, "Password must be at least 8 characters long.")
            return redirect('users:register')
        
        # Basic Validation
        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, "Email already registered.")
            return redirect('users:register')
            
        try:
            # Create User
            username = email.split('@')[0]  # Simple username generation
            # Ensure unique username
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
            
            # Update Profile (Auto-created by signal, but we update it)
            if hasattr(user, 'profile'):
                user.profile.phone = phone
                user.profile.save()
            
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, "Account created successfully!")
            return redirect('users:dashboard')
            
        except Exception as e:
            messages.error(request, f"Error creating account: {str(e)}")
            
    return render(request, 'users/login_register.html', {'tab': 'register'})


def logout_view(request):
    """Logout user"""
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect('home')


def password_reset(request):
    """Password reset page"""
    if request.method == 'POST':
        email = _normalize_login_id(request.POST.get('email', ''))
        new_password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if not email:
            messages.error(request, "Email is required.")
            return render(request, 'users/password_reset.html')

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            messages.error(request, "No account found with this email.")
            return render(request, 'users/password_reset.html')

        if new_password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return render(request, 'users/password_reset.html')

        if len(new_password) < 8:
            messages.error(request, "Password must be at least 8 characters long.")
            return render(request, 'users/password_reset.html')

        user.set_password(new_password)
        user.save(update_fields=['password'])
        messages.success(request, "Password reset successful. Please log in with your new password.")
        return redirect('users:login')

    return render(request, 'users/password_reset.html')


def dashboard(request):
    """User dashboard"""
    return render(request, 'users/dashboard.html')


@login_required
def providers_list(request):
    """All currently available providers for user panel."""
    try:
        from apps.core.models import ServiceProvider, Service
        _sync_provider_services_to_core()

        providers = (
            ServiceProvider.objects.filter(
                is_available=True,
            ).filter(approved_core_provider_q())
            .select_related('user')
            .order_by('-rating', '-completed_jobs')
            .distinct()[:200]
        )

        provider_rows = []
        for provider in providers:
            top_service = Service.objects.filter(
                provider=provider,
                is_active=True,
                is_available=True,
            ).order_by('base_price').first()
            if not top_service:
                continue

            display_name = provider.business_name or provider.user.get_full_name() or provider.user.username
            provider_rows.append({
                'id': provider.id,
                'name': display_name,
                'specialization': provider.skill_tags or 'General Services',
                'rating': float(provider.rating) if provider.rating else 4.5,
                'review_count': provider.review_count or 0,
                'completed_jobs': provider.completed_jobs or 0,
                'hourly_rate': float(top_service.base_price),
                'service_id': top_service.id,
                'service_title': top_service.title,
                'avatar_initials': ''.join([name[0].upper() for name in display_name.split()[:2]]) or display_name[:2].upper(),
                'avatar_color': ['blue', 'purple', 'orange', 'green', 'red', 'pink', 'indigo', 'cyan'][hash(provider.id) % 8],
            })
    except Exception:
        provider_rows = []

    return render(request, 'users/providers_list.html', {
        'providers': provider_rows,
    })


def profile(request):
    """User profile view - handles both display and updates"""
    if request.method == 'POST':
        # Handle profile update via AJAX
        try:
            user = request.user
            
            # Update User model fields
            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            
            if first_name:
                user.first_name = first_name
            if last_name:
                user.last_name = last_name
            user.save()
            
            # Update Profile model fields
            profile = user.profile
            
            phone = request.POST.get('phone', '').strip()
            gender = request.POST.get('gender', '').strip()
            date_of_birth = request.POST.get('date_of_birth', '').strip()
            
            if phone:
                profile.phone = phone
            if gender:
                profile.gender = gender
            if date_of_birth:
                profile.date_of_birth = date_of_birth
            else:
                profile.date_of_birth = None
                
            profile.save()
            
            return JsonResponse({
                'success': True,
                'message': 'Profile updated successfully!',
                'data': {
                    'first_name': user.first_name,
                    'last_name': user.last_name,
                    'phone': profile.phone or '',
                    'gender': profile.gender or '',
                    'date_of_birth': str(profile.date_of_birth) if profile.date_of_birth else '',
                }
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error updating profile: {str(e)}'
            }, status=400)
    
    return render(request, 'users/profile.html')


def add_address(request):
    """Add a new address via AJAX"""
    if request.method == 'POST':
        try:
            address_type = request.POST.get('addressType', 'home')
            full_address = request.POST.get('full_address')
            city = request.POST.get('city')
            pincode = request.POST.get('pincode')
            is_default = request.POST.get('is_default') == 'on'
            
            if not all([full_address, city, pincode]):
                return JsonResponse({
                    'success': False,
                    'message': 'All fields are required.'
                }, status=400)
            
            Address.objects.create(
                user=request.user,
                address_type=address_type,
                full_address=full_address,
                city=city,
                pincode=pincode,
                is_default=is_default
            )
            
            return JsonResponse({
                'success': True,
                'message': 'Address added successfully!'
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error adding address: {str(e)}'
            }, status=400)
    return redirect('users:profile')


def delete_address(request, address_id):
    """Delete an address"""
    try:
        address = Address.objects.get(id=address_id, user=request.user)
        address.delete()
        messages.success(request, "Address deleted successfully.")
    except Address.DoesNotExist:
        messages.error(request, "Address not found.")
    except Exception as e:
        messages.error(request, f"Error deleting address: {str(e)}")
        
    return redirect('users:profile')


def profile_edit(request):
    """User profile edit - redirect to profile page"""
    return redirect('users:profile')


def _get_or_create_user_settings(user):
    settings_obj, _ = UserSettings.objects.get_or_create(user=user)
    return settings_obj


def _count_active_sessions_for_user(user_id):
    count = 0
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        data = session.get_decoded()
        if data.get('_auth_user_id') == str(user_id):
            count += 1
    return count


@login_required
@ensure_csrf_cookie
def settings(request):
    """User settings page."""
    user_settings = _get_or_create_user_settings(request.user)
    context = {
        'user_settings': user_settings,
        'active_session_count': _count_active_sessions_for_user(request.user.id),
        'wallet_balance': float(getattr(request.user.profile, 'wallet_balance', 0) or 0),
        'last_login': request.user.last_login,
    }
    return render(request, 'users/settings.html', context)


@login_required
def notification_settings(request):
    """Notification settings page."""
    return render(request, 'users/notification_settings.html')


@csrf_exempt
@login_required
@require_POST
def api_update_user_setting(request):
    """Save a single settings key/value pair in real-time."""
    key = (request.POST.get('key') or '').strip()
    value = request.POST.get('value')
    user_settings = _get_or_create_user_settings(request.user)

    bool_fields = {
        'push_notifications',
        'email_notifications',
        'sms_alerts',
        'promotional_offers',
        'two_factor_enabled',
        'dark_mode',
        'auto_pay_enabled',
    }
    choice_fields = {
        'language': {'en', 'hi', 'mr'},
        'preferred_payment_method': {'card', 'upi', 'cash'},
    }

    if key in bool_fields:
        normalized = str(value).lower()
        setattr(user_settings, key, normalized in {'1', 'true', 'yes', 'on'})
    elif key in choice_fields:
        normalized = str(value).strip().lower()
        if normalized not in choice_fields[key]:
            return JsonResponse({'success': False, 'error': 'Invalid value.'}, status=400)
        setattr(user_settings, key, normalized)
    else:
        return JsonResponse({'success': False, 'error': 'Unsupported setting key.'}, status=400)

    user_settings.save(update_fields=[key, 'updated_at'])
    return JsonResponse({'success': True, 'key': key, 'value': getattr(user_settings, key)})


@csrf_exempt
@login_required
@require_POST
def api_change_password(request):
    """Change current user's password from settings page."""
    old_password = request.POST.get('old_password', '')
    new_password = request.POST.get('new_password', '')
    confirm_password = request.POST.get('confirm_password', '')

    if not request.user.check_password(old_password):
        return JsonResponse({'success': False, 'error': 'Current password is incorrect.'}, status=400)
    if len(new_password) < 8:
        return JsonResponse({'success': False, 'error': 'New password must be at least 8 characters.'}, status=400)
    if new_password != confirm_password:
        return JsonResponse({'success': False, 'error': 'New password and confirm password do not match.'}, status=400)

    request.user.set_password(new_password)
    request.user.save(update_fields=['password'])
    update_session_auth_hash(request, request.user)

    return JsonResponse({'success': True, 'message': 'Password updated successfully.'})


@csrf_exempt
@login_required
@require_POST
def api_logout_other_sessions(request):
    """Log out all sessions except the current browser session."""
    current_session_key = request.session.session_key
    removed = 0
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        data = session.get_decoded()
        if data.get('_auth_user_id') == str(request.user.id) and session.session_key != current_session_key:
            session.delete()
            removed += 1

    return JsonResponse({
        'success': True,
        'removed_sessions': removed,
        'active_session_count': _count_active_sessions_for_user(request.user.id),
    })


@csrf_exempt
@login_required
@require_POST
def api_delete_account(request):
    """Delete current user account permanently."""
    confirm_text = (request.POST.get('confirm_text') or '').strip()
    password = request.POST.get('password', '')

    if confirm_text != 'DELETE':
        return JsonResponse({'success': False, 'error': 'Please type DELETE to confirm.'}, status=400)

    if request.user.has_usable_password() and not request.user.check_password(password):
        return JsonResponse({'success': False, 'error': 'Password is incorrect.'}, status=400)

    user = request.user
    logout(request)
    user.delete()
    return JsonResponse({'success': True, 'redirect_url': '/'})


@login_required
@login_required
def api_account_stats(request):
    """API endpoint for real-time account statistics"""
    try:
        from apps.bookings.models import Booking
        from apps.core.models import Review as ProviderReview
        
        user = request.user
        
        # Get booking statistics
        total_bookings = Booking.objects.filter(customer=user).count()
        completed_bookings = Booking.objects.filter(
            customer=user,
            status='completed'
        ).count()
        
        # Get reviews given by current user
        reviews_qs = ProviderReview.objects.filter(customer=user)
        reviews_given = reviews_qs.count()

        # User's average rating given to providers
        average_rating = float(reviews_qs.aggregate(avg=Avg('rating')).get('avg') or 0)

        # Success rate
        success_rate = round((completed_bookings / total_bookings) * 100, 1) if total_bookings else 0

        # Wallet balance from persistent profile
        wallet_balance = float(getattr(user.profile, 'wallet_balance', 0) or 0)
        
        return JsonResponse({
            'success': True,
            'total_bookings': total_bookings,
            'completed_bookings': completed_bookings,
            'reviews_given': reviews_given,
            'average_rating': average_rating,
            'success_rate': success_rate,
            'wallet_balance': wallet_balance,
            'updated_at': timezone.now().isoformat(),
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e),
            'total_bookings': 0,
            'completed_bookings': 0,
            'reviews_given': 0,
            'average_rating': 0,
            'success_rate': 0,
            'wallet_balance': 0
        }, status=400)


@login_required
def api_bookable_services(request):
    """All currently bookable services for booking modal (live, not popularity-limited)."""
    try:
        from apps.core.models import Service
        _sync_provider_services_to_core()

        services = (
            Service.objects.filter(
                is_active=True,
                is_available=True,
            ).filter(approved_core_provider_q('provider__'))
            .select_related('category', 'provider', 'provider__user')
            .order_by('category__name', 'title', 'base_price')
        )
        if not services.exists():
            services = Service.objects.none()

        services_data = []
        for service in services:
            provider_name = service.provider.business_name or service.provider.user.get_full_name() or service.provider.user.username
            services_data.append({
                'id': service.id,
                'title': service.title,
                'category': service.category.name,
                'base_price': float(service.base_price),
                'visit_fee': float(service.visit_fee),
                'tax_percentage': float(service.tax_percentage),
                'tax_amount': float(service.tax_amount),
                'subtotal': float(service.subtotal),
                'total_price': float(service.total_price),
                'duration_minutes': service.duration_minutes,
                'provider_name': provider_name,
            })

        response = JsonResponse({
            'success': True,
            'services': services_data,
            'count': len(services_data),
        })
        response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return response
    except Exception as e:
        response = JsonResponse({
            'success': False,
            'error': str(e),
            'services': [],
            'count': 0,
        }, status=400)
        response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return response


@login_required
def api_popular_services(request):
    """API endpoint for popular services with live provider availability."""
    try:
        from apps.core.models import Service
        _sync_provider_services_to_core()

        services = (
            Service.objects.filter(
                is_active=True,
                is_available=True,
            ).filter(approved_core_provider_q('provider__'))
            .select_related('category', 'provider')
            .annotate(
                active_provider_count=Count(
                    'category__services__provider',
                    filter=Q(
                        category__services__is_active=True,
                        category__services__is_available=True,
                        category__services__provider__is_available=True,
                    ) & approved_core_provider_q('category__services__provider__'),
                    distinct=True,
                )
            )
            .order_by('-review_count', '-average_rating', 'base_price')[:24]
        )

        services_data = []
        for service in services:
            services_data.append({
                'id': service.id,
                'title': service.title,
                'category': service.category.name,
                'icon': service.category.icon or 'fas fa-tools',
                'base_price': float(service.base_price),
                'total_price': float(service.total_price),
                'duration_minutes': service.duration_minutes,
                'provider_count': max(1, service.active_provider_count),
            })

        response = JsonResponse({
            'success': True,
            'services': services_data,
            'count': len(services_data),
        })
        response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return response
    except Exception as e:
        response = JsonResponse({
            'success': False,
            'error': str(e),
            'services': [],
            'count': 0,
        }, status=400)
        response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return response


@login_required
def api_available_providers(request):
    """API endpoint for available providers near user"""
    try:
        from apps.core.models import ServiceProvider, Service
        _sync_provider_services_to_core()
        service_id = request.GET.get('service_id')
        selected_service = None
        if service_id:
            selected_service = Service.objects.filter(
                id=service_id,
                is_active=True,
                is_available=True,
            ).filter(approved_core_provider_q('provider__')).select_related('category').first()
        
        # Get available providers
        providers = ServiceProvider.objects.filter(
            approved_core_provider_q()
        ).select_related('user').order_by('-rating', '-completed_jobs')

        if selected_service:
            providers = providers.filter(
                services__category=selected_service.category,
                services__is_active=True,
                services__is_available=True,
            )
        else:
            providers = providers.filter(services__is_active=True, services__is_available=True)
        providers = providers.distinct()[:100]
        
        providers_data = []
        for provider in providers:
            service_qs = Service.objects.filter(provider=provider, is_active=True, is_available=True)
            if selected_service:
                service_qs = service_qs.filter(category=selected_service.category)
            top_service = service_qs.order_by('base_price').first()
            display_name = provider.business_name or provider.user.get_full_name() or provider.user.username
            providers_data.append({
                'id': provider.id,
                'name': display_name,
                'specialization': provider.skill_tags or 'General Services',
                'rating': float(provider.rating) if provider.rating else 4.5,
                'review_count': provider.review_count or 0,
                'hourly_rate': float(top_service.base_price) if top_service else 300,
                'service_id': top_service.id if top_service else None,
                'service_title': top_service.title if top_service else 'Service',
                'completed_jobs': provider.completed_jobs or 0,
                'is_available': provider.is_available,
                'online_status': provider.is_available,
                'avatar_initials': ''.join([name[0].upper() for name in display_name.split()[:2]]) or display_name[:2].upper(),
                'avatar_color': ['blue', 'purple', 'orange', 'green', 'red', 'pink', 'indigo', 'cyan'][hash(provider.id) % 8]
            })
        
        response = JsonResponse({
            'success': True,
            'providers': providers_data,
            'count': len(providers_data)
        })
        response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return response
    except Exception as e:
        response = JsonResponse({
            'success': False,
            'error': str(e),
            'providers': [],
            'count': 0
        }, status=400)
        response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return response


@login_required
def api_user_bookings(request):
    """API endpoint for user's bookings with provider details"""
    try:
        from apps.bookings.models import Booking
        user = request.user
        
        # Get filter parameter
        status_filter = request.GET.get('status', 'all')
        
        # Build query
        bookings_query = Booking.objects.filter(customer=user)
        if status_filter != 'all':
            bookings_query = bookings_query.filter(status=status_filter)
        
        bookings = bookings_query.select_related(
            'service', 'provider', 'review'
        ).order_by('-created_at')[:15]
        
        bookings_data = []
        for booking in bookings:
            provider = booking.provider if hasattr(booking, 'provider') else None
            provider_data = {}
            payment_meta = _extract_booking_payment_meta(getattr(booking, 'notes', ''))
            payment_method_raw = (payment_meta.get('method') or 'cash').lower()
            payment_status_raw = (payment_meta.get('status') or 'pending').lower()
            review_obj = getattr(booking, 'review', None)
            can_pay_now = (
                booking.status == 'accepted'
                and payment_status_raw != 'paid'
            )
            can_cancel = (
                booking.status in {'pending', 'accepted', 'in_progress'}
                and not (payment_method_raw in {'upi', 'card', 'netbanking'} and payment_status_raw == 'paid')
            )
            
            if provider:
                provider_name = provider.business_name or provider.user.get_full_name() or provider.user.username
                provider_data = {
                    'id': provider.id,
                    'name': provider_name,
                    'rating': float(provider.rating) if provider.rating else 4.5,
                    'avatar_initials': ''.join([n[0].upper() for n in provider_name.split()[:2]]) or provider_name[:2].upper(),
                }
            
            bookings_data.append({
                'id': booking.id,
                'service_title': booking.service.title if hasattr(booking, 'service') else 'Service',
                'booking_date': booking.booking_date.isoformat() if hasattr(booking, 'booking_date') else '',
                'booking_time': str(booking.booking_time) if hasattr(booking, 'booking_time') else '',
                'total_amount': float(booking.total_amount) if hasattr(booking, 'total_amount') else 0,
                'status': booking.status,
                'status_display': booking.get_status_display() if hasattr(booking, 'get_status_display') else booking.status.title(),
                'provider': provider_data,
                'created_at': booking.created_at.isoformat() if hasattr(booking, 'created_at') else '',
                'notes': getattr(booking, 'notes', '') or '',
                'payment_method': payment_method_raw.replace('_', ' ').title(),
                'payment_status': payment_status_raw.title(),
                'can_pay_now': can_pay_now,
                'can_cancel': can_cancel,
                'checkout_url': f"/payments/checkout/{booking.id}/" if can_pay_now else '',
                'can_download_receipt': _can_download_booking_receipt(booking, payment_meta),
                'receipt_url': f"/bookings/{booking.id}/receipt/",
                'can_review': booking.status == 'completed' and review_obj is None,
                'has_review': review_obj is not None,
                'my_rating': review_obj.rating if review_obj else None,
                'my_review': review_obj.comment if review_obj else '',
            })
        
        return JsonResponse({
            'bookings': bookings_data,
            'count': len(bookings_data)
        })
    except Exception as e:
        return JsonResponse({
            'error': str(e),
            'bookings': [],
            'count': 0
        }, status=400)


@login_required
@require_POST
def api_submit_booking_review(request, booking_id):
    from apps.bookings.models import Booking

    booking = Booking.objects.select_related('provider', 'service').filter(id=booking_id, customer=request.user).first()
    if booking is None:
        return JsonResponse({'success': False, 'error': 'Booking not found.'}, status=404)
    if booking.status != 'completed':
        return JsonResponse({'success': False, 'error': 'You can review only completed bookings.'}, status=400)

    try:
        rating = int((request.POST.get('rating') or '').strip())
    except ValueError:
        return JsonResponse({'success': False, 'error': 'Please select a valid rating.'}, status=400)
    if rating < 1 or rating > 5:
        return JsonResponse({'success': False, 'error': 'Rating must be between 1 and 5.'}, status=400)

    comment = (request.POST.get('comment') or '').strip()

    review, _ = ProviderReview.objects.update_or_create(
        booking=booking,
        defaults={
            'provider': booking.provider,
            'customer': request.user,
            'rating': rating,
            'comment': comment,
        }
    )

    provider_reviews = ProviderReview.objects.filter(provider=booking.provider)
    provider_rating_avg = provider_reviews.aggregate(avg=Avg('rating'))['avg'] or 0
    provider_review_count = provider_reviews.count()

    booking.provider.rating = round(float(provider_rating_avg), 2)
    booking.provider.review_count = provider_review_count
    booking.provider.save(update_fields=['rating', 'review_count'])

    service_reviews = ProviderReview.objects.filter(booking__service=booking.service)
    service_rating_avg = service_reviews.aggregate(avg=Avg('rating'))['avg'] or 0
    booking.service.average_rating = round(float(service_rating_avg), 2)
    booking.service.review_count = service_reviews.count()
    booking.service.save(update_fields=['average_rating', 'review_count', 'updated_at'])

    if ProviderProfile is not None:
        ProviderProfile.objects.filter(user=booking.provider.user).update(
            average_rating=round(float(provider_rating_avg), 2),
            total_reviews=provider_review_count,
        )

    return JsonResponse({
        'success': True,
        'review': {
            'id': review.id,
            'rating': review.rating,
            'comment': review.comment,
        },
        'provider': {
            'rating': round(float(provider_rating_avg), 2),
            'review_count': provider_review_count,
        }
    })


@login_required
def api_dashboard_notifications(request):
    """
    Lightweight notification summary for dashboard bell icon.
    Derived from recent bookings to avoid introducing a new model.
    """
    from apps.bookings.models import Booking
    from apps.admin_dashboard.models import Complaint

    seen_at_raw = request.session.get('dashboard_notifications_seen_at')
    seen_dt = parse_datetime(seen_at_raw) if seen_at_raw else None
    if seen_dt and timezone.is_naive(seen_dt):
        seen_dt = timezone.make_aware(seen_dt, timezone.get_current_timezone())

    recent_bookings = Booking.objects.filter(customer=request.user).order_by('-updated_at')[:20]
    reacted_complaints = Complaint.objects.filter(user=request.user).exclude(status='pending', admin_notes='').order_by('-updated_at')[:20]

    if seen_dt:
        unread_count = recent_bookings.filter(updated_at__gt=seen_dt).count()
        unread_count += reacted_complaints.filter(updated_at__gt=seen_dt).count()
    else:
        unread_count = recent_bookings.count() + reacted_complaints.count()

    return JsonResponse({
        'unread_count': unread_count,
        'has_unread': unread_count > 0
    })


@login_required
@require_POST
def api_mark_dashboard_notifications_read(request):
    """Mark dashboard notifications as read in session."""
    request.session['dashboard_notifications_seen_at'] = timezone.now().isoformat()
    request.session.modified = True
    return JsonResponse({'success': True, 'unread_count': 0})


@login_required
def api_city_suggestions(request):
    """Live city suggestions for dashboard location selector."""
    query = (request.GET.get('q') or '').strip()
    try:
        limit = int(request.GET.get('limit', 8))
    except (TypeError, ValueError):
        limit = 8
    limit = max(1, min(limit, 20))

    base_cities = [
        'Mumbai, MH', 'Delhi, DL', 'Bengaluru, KA', 'Pune, MH', 'Hyderabad, TS',
        'Chennai, TN', 'Ahmedabad, GJ', 'Kolkata, WB', 'Jaipur, RJ', 'Lucknow, UP',
        'Surat, GJ', 'Indore, MP', 'Bhopal, MP', 'Nagpur, MH', 'Patna, BR',
        'Chandigarh, CH', 'Kochi, KL', 'Coimbatore, TN', 'Noida, UP', 'Gurugram, HR',
        'Visakhapatnam, AP', 'Kanpur, UP', 'Nashik, MH', 'Vadodara, GJ', 'Mysuru, KA',
    ]

    dynamic_cities = []
    if query:
        dynamic_cities.extend(
            list(
                Address.objects.filter(city__icontains=query)
                .exclude(city__isnull=True)
                .exclude(city__exact='')
                .values_list('city', flat=True)
                .distinct()[:20]
            )
        )
        if ProviderProfile is not None:
            dynamic_cities.extend(
                list(
                    ProviderProfile.objects.filter(city__icontains=query)
                    .exclude(city__isnull=True)
                    .exclude(city__exact='')
                    .values_list('city', flat=True)
                    .distinct()[:20]
                )
            )

    merged = []
    seen = set()
    for city in dynamic_cities + base_cities:
        normalized = str(city or '').strip()
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(normalized)

    normalized_query = query.lower()
    if normalized_query:
        filtered = [c for c in merged if normalized_query in c.lower()]
    else:
        filtered = merged

    def _score(city_name):
        lowered = city_name.lower()
        if not normalized_query:
            return (0, city_name)
        if lowered.startswith(normalized_query):
            return (0, city_name)
        return (1, city_name)

    suggestions = sorted(filtered, key=_score)[:limit]
    return JsonResponse({'success': True, 'query': query, 'suggestions': suggestions})

