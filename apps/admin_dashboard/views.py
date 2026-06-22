from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib import messages
from django.db.models import Sum, Count, Q
from django.http import HttpResponse, JsonResponse
from django.utils.text import slugify
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST
from django.urls import reverse
import csv
import json
from io import BytesIO
try:
    from PIL import Image, ImageDraw
except Exception:
    Image = None
    ImageDraw = None
from apps.core.models import ServiceProvider, Category, Service, ProviderDocument
from apps.bookings.models import Booking
from .models import Complaint, Promotion
try:
    from apps.provider.models import ServiceProvider as ProviderProfile
except Exception:
    ProviderProfile = None

STATIC_ADMIN_USERNAME = "houseaid_admin"
STATIC_ADMIN_EMAIL = "admin@houseaid.local"
STATIC_ADMIN_PASSWORD = "Admin@12345"


def _extract_booking_payment_meta(notes):
    text = notes or ''
    meta = {'method': 'cash', 'status': 'pending'}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('[PAYMENT_METHOD]='):
            meta['method'] = line.split('=', 1)[1].strip().lower() or 'cash'
        elif line.startswith('[PAYMENT_STATUS]='):
            meta['status'] = line.split('=', 1)[1].strip().lower() or 'pending'
    return meta


def _is_payment_captured(booking):
    meta = _extract_booking_payment_meta(getattr(booking, 'notes', ''))
    method = (meta.get('method') or 'cash').lower()
    status = (meta.get('status') or 'pending').lower()
    if method == 'cash':
        return booking.status == 'completed'
    return status == 'paid'


def _admin_revenue_total():
    total = 0.0
    for booking in Booking.objects.all():
        if _is_payment_captured(booking):
            total += round(float(booking.total_amount or 0) * 0.10, 2)
    return total


def _build_simple_pdf(lines):
    """Generate a minimal one-page PDF from plain text lines without external libs."""
    safe_lines = [line.replace("(", "[").replace(")", "]") for line in lines[:60]]
    content_lines = ["BT", "/F1 10 Tf", "40 800 Td", "14 TL"]
    for i, line in enumerate(safe_lines):
        if i == 0:
            content_lines.append(f"({line}) Tj")
        else:
            content_lines.append(f"T* ({line}) Tj")
    content_lines.append("ET")
    stream_text = "\n".join(content_lines)
    stream_bytes = stream_text.encode("latin-1", errors="replace")

    objects = []
    objects.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
    objects.append(b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n")
    objects.append(b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n")
    objects.append(b"4 0 obj << /Length " + str(len(stream_bytes)).encode() + b" >> stream\n" + stream_bytes + b"\nendstream endobj\n")
    objects.append(b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")

    pdf = b"%PDF-1.4\n"
    offsets = []
    for obj in objects:
        offsets.append(len(pdf))
        pdf += obj
    xref_offset = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n"
    for off in offsets:
        pdf += f"{off:010d} 00000 n \n".encode()
    pdf += b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref_offset).encode() + b"\n%%EOF"
    return pdf

def admin_required(view_func):
    """Decorator to check if user is staff"""
    return user_passes_test(lambda u: u.is_authenticated and u.is_staff, login_url='users:login')(view_func)


def admin_login(request):
    """Admin login for admin module."""
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('admin_dashboard:dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = None
        # Keep static admin credentials working.
        if username == STATIC_ADMIN_USERNAME and password == STATIC_ADMIN_PASSWORD:
            user, _ = User.objects.get_or_create(
                username=STATIC_ADMIN_USERNAME,
                defaults={
                    'email': STATIC_ADMIN_EMAIL,
                    'is_staff': True,
                    'is_superuser': False,
                }
            )
            user.email = STATIC_ADMIN_EMAIL
            user.is_staff = True
            user.is_superuser = False
            user.is_active = True
            user.set_password(STATIC_ADMIN_PASSWORD)
            user.save()
            user = authenticate(request, username=STATIC_ADMIN_USERNAME, password=STATIC_ADMIN_PASSWORD)
        else:
            # Allow normal admin users to log in with username or email.
            login_username = username
            if '@' in username:
                matched = User.objects.filter(email__iexact=username).first()
                if matched:
                    login_username = matched.username
            user = authenticate(request, username=login_username, password=password)

        if user is None:
            messages.error(request, "Invalid admin username/email or password.")
            return redirect('users:login')
        if not user.is_staff:
            messages.error(request, "Admin access denied. Ask admin to set is_staff=True for your account.")
            return redirect('users:login')

        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, "Welcome to Admin Panel.")
        return redirect('admin_dashboard:dashboard')

    return render(request, 'admin/login.html')


def admin_logout(request):
    """Admin logout."""
    logout(request)
    messages.info(request, "Admin logged out successfully.")
    return redirect('users:login')

@admin_required
def dashboard(request):
    """Admin Overview Dashboard"""
    stats = {
        'total_users': User.objects.count(),
        'total_providers': ServiceProvider.objects.count(),
        'total_bookings': Booking.objects.count(),
        'pending_verifications': ServiceProvider.objects.filter(is_verified=False).count(),
        'total_revenue': _admin_revenue_total(),
    }
    
    recent_bookings = Booking.objects.all()[:5]
    recent_complaints = Complaint.objects.filter(status='pending')[:5]
    
    return render(request, 'admin/dashboard.html', {
        'stats': stats,
        'recent_bookings': recent_bookings,
        'recent_complaints': recent_complaints
    })


@admin_required
def api_dashboard_stats(request):
    """Live dashboard stats for admin cards."""
    stats = {
        'total_users': User.objects.count(),
        'total_providers': ServiceProvider.objects.count(),
        'total_bookings': Booking.objects.count(),
        'pending_verifications': ServiceProvider.objects.filter(is_verified=False).count(),
        'total_revenue': _admin_revenue_total(),
    }
    return JsonResponse({'success': True, 'stats': stats})


def _admin_notification_seen_at(request):
    raw = request.session.get('admin_dashboard_notifications_seen_at')
    if not raw:
        return None
    dt = parse_datetime(raw)
    if dt is None:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _build_admin_notifications():
    items = []

    for provider in ServiceProvider.objects.filter(is_verified=False).select_related('user').order_by('-created_at')[:20]:
        items.append({
            'id': f'provider-{provider.id}',
            'title': 'Provider verification pending',
            'message': f"{provider.business_name or provider.user.username} is waiting for verification.",
            'category': 'providers',
            'created_at_dt': provider.created_at,
            'created_at': provider.created_at.isoformat(),
            'action_url': reverse('admin_dashboard:provider_management'),
            'icon': 'fa-user-check',
            'icon_bg_class': 'bg-amber-50 text-amber-600',
        })

    for complaint in Complaint.objects.filter(status='pending').select_related('user').order_by('-created_at')[:20]:
        items.append({
            'id': f'complaint-{complaint.id}',
            'title': 'New complaint requires review',
            'message': f"{complaint.user.username}: {complaint.subject}",
            'category': 'support',
            'created_at_dt': complaint.created_at,
            'created_at': complaint.created_at.isoformat(),
            'action_url': reverse('admin_dashboard:support_center'),
            'icon': 'fa-triangle-exclamation',
            'icon_bg_class': 'bg-red-50 text-red-600',
        })

    for booking in Booking.objects.filter(status='pending').select_related('customer', 'service').order_by('-created_at')[:20]:
        items.append({
            'id': f'booking-{booking.id}',
            'title': 'New booking pending',
            'message': f"{booking.customer.username} requested {booking.service.title}.",
            'category': 'bookings',
            'created_at_dt': booking.created_at,
            'created_at': booking.created_at.isoformat(),
            'action_url': reverse('admin_dashboard:booking_management'),
            'icon': 'fa-calendar-check',
            'icon_bg_class': 'bg-blue-50 text-blue-600',
        })

    items.sort(key=lambda row: row['created_at_dt'], reverse=True)
    return items


@admin_required
def api_admin_notification_summary(request):
    notifications = _build_admin_notifications()
    seen_at = _admin_notification_seen_at(request)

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
        'unread_count': unread_count,
        'count': len(payload),
        'notifications': payload,
    })


@admin_required
@require_POST
def api_mark_admin_notifications_read(request):
    request.session['admin_dashboard_notifications_seen_at'] = timezone.now().isoformat()
    request.session.modified = True
    return JsonResponse({'success': True})

@admin_required
def user_management(request):
    """View and block users"""
    search = request.GET.get('q', '').strip()
    users = User.objects.all().select_related('profile', 'service_provider').order_by('-date_joined')
    if search:
        users = users.filter(
            Q(username__icontains=search) |
            Q(email__icontains=search) |
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search)
        )
    user_rows = []
    for user in users:
        if user.is_staff:
            role_label = 'Admin'
            role_classes = 'bg-purple-100 text-purple-700'
        elif hasattr(user, 'service_provider'):
            role_label = 'Service Provider'
            role_classes = 'bg-orange-100 text-orange-700'
        else:
            role_label = 'User'
            role_classes = 'bg-blue-100 text-blue-700'

        user_rows.append({
            'user': user,
            'role_label': role_label,
            'role_classes': role_classes,
        })

    return render(request, 'admin/users.html', {
        'user_rows': user_rows,
        'search_query': search,
    })

@admin_required
def provider_management(request):
    """Approve/Verify providers"""
    providers = ServiceProvider.objects.all().order_by('-created_at')
    return render(request, 'admin/providers.html', {'providers': providers})

@admin_required
def verify_provider(request, provider_id):
    """Verify a provider and their documents"""
    provider = get_object_or_404(ServiceProvider, id=provider_id)
    provider_profile = ProviderProfile.objects.filter(user=provider.user).first() if ProviderProfile is not None else None
    provider_documents = provider_profile.documents.all().order_by('-upload_date') if provider_profile is not None else []

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'verify':
            if provider_profile is not None:
                required_types = {'aadhar', 'pan', 'selfie'}
                uploaded_types = set(
                    provider_profile.documents.filter(document_type__in=required_types).values_list('document_type', flat=True)
                )
                missing_types = sorted(required_types - uploaded_types)
                if missing_types:
                    label_map = {'aadhar': 'Aadhaar Card', 'pan': 'PAN Card', 'selfie': 'Live Selfie'}
                    missing_labels = ', '.join(label_map.get(item, item) for item in missing_types)
                    messages.error(request, f"Cannot verify provider. Missing required documents: {missing_labels}.")
                    return redirect('admin_dashboard:verify_provider', provider_id=provider.id)

            provider.is_verified = True
            provider.save()
            # Mark all their docs as verified too
            provider.documents.all().update(is_verified=True)
            if provider_profile is not None:
                provider_profile.documents.all().update(is_verified=True)
                ProviderProfile.objects.filter(user=provider.user).update(
                    is_verified=True,
                    aadhar_verified=True,
                    pan_verified=True,
                    verification_status='approved',
                    verification_date=timezone.now(),
                )
        elif action == 'reject':
            provider.is_verified = False
            provider.save()
            if provider_profile is not None:
                provider_profile.documents.all().update(is_verified=False)
                ProviderProfile.objects.filter(user=provider.user).update(
                    is_verified=False,
                    aadhar_verified=False,
                    pan_verified=False,
                    verification_status='rejected',
                    verification_date=timezone.now(),
                )
        return redirect('admin_dashboard:provider_management')
    
    documents = provider.documents.all()
    return render(request, 'admin/verify_provider.html', {
        'provider': provider,
        'documents': documents,
        'provider_profile': provider_profile,
        'provider_documents': provider_documents,
    })

@admin_required
def booking_management(request):
    """Global booking monitor"""
    status_filter = request.GET.get('status', '').strip()
    search = request.GET.get('q', '').strip()

    bookings = Booking.objects.select_related('customer', 'provider', 'service').order_by('-created_at')
    if status_filter:
        bookings = bookings.filter(status=status_filter)
    if search:
        query = (
            Q(customer__username__icontains=search) |
            Q(provider__business_name__icontains=search) |
            Q(service__title__icontains=search)
        )
        if search.isdigit():
            query = query | Q(id=int(search))
        bookings = bookings.filter(query)

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="bookings_report.csv"'
        writer = csv.writer(response)
        writer.writerow(['Booking ID', 'Customer', 'Provider', 'Service', 'Status', 'Amount', 'Created At'])
        for booking in bookings:
            writer.writerow([
                booking.id,
                booking.customer.username,
                booking.provider.business_name,
                booking.service.title,
                booking.status,
                booking.total_amount,
                booking.created_at.strftime('%Y-%m-%d %H:%M'),
            ])
        return response
    if request.GET.get('export') == 'json':
        data = []
        for booking in bookings:
            data.append({
                'booking_id': booking.id,
                'customer': booking.customer.username,
                'provider': booking.provider.business_name,
                'service': booking.service.title,
                'status': booking.status,
                'amount': str(booking.total_amount),
                'created_at': booking.created_at.strftime('%Y-%m-%d %H:%M'),
            })
        response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
        response['Content-Disposition'] = 'attachment; filename="bookings_report.json"'
        return response
    if request.GET.get('export') == 'pdf':
        lines = [
            "HouseAid Bookings Report",
            f"Filters: status={status_filter or 'all'}, query={search or 'none'}",
            "----------------------------------------",
        ]
        for booking in bookings[:200]:
            lines.append(f"#{booking.id} | {booking.customer.username} | {booking.provider.business_name} | {booking.get_status_display()} | Rs {booking.total_amount}")
        response = HttpResponse(_build_simple_pdf(lines), content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="bookings_report.pdf"'
        return response
    if request.GET.get('export') in ('png', 'jpg'):
        fmt = request.GET.get('export')
        if Image is None or ImageDraw is None:
            messages.error(request, "Image export is unavailable in this environment.")
            return redirect('admin_dashboard:booking_management')
        img = Image.new('RGB', (1600, 1000), color='white')
        draw = ImageDraw.Draw(img)
        draw.text((20, 20), "HouseAid Bookings Report", fill='black')
        draw.text((20, 50), f"Filters: status={status_filter or 'all'} query={search or 'none'}", fill='black')
        y = 90
        for booking in bookings[:35]:
            line = f"#{booking.id} | {booking.customer.username} | {booking.provider.business_name} | {booking.get_status_display()} | Rs {booking.total_amount}"
            draw.text((20, y), line[:180], fill='black')
            y += 24
        buffer = BytesIO()
        img_format = 'PNG' if fmt == 'png' else 'JPEG'
        mime = 'image/png' if fmt == 'png' else 'image/jpeg'
        img.save(buffer, format=img_format)
        buffer.seek(0)
        response = HttpResponse(buffer.read(), content_type=mime)
        response['Content-Disposition'] = f'attachment; filename="bookings_report.{fmt}"'
        return response

    return render(request, 'admin/bookings.html', {
        'bookings': bookings,
        'selected_status': status_filter,
        'search_query': search,
        'status_choices': Booking.STATUS_CHOICES,
    })


@admin_required
def update_booking_status_admin(request, booking_id):
    """Admin updates booking status."""
    booking = get_object_or_404(Booking, id=booking_id)
    if request.method == 'POST':
        new_status = request.POST.get('status', '').strip()
        valid_statuses = {choice[0] for choice in Booking.STATUS_CHOICES}
        if new_status in valid_statuses:
            booking.status = new_status
            booking.save(update_fields=['status', 'updated_at'])
            messages.success(request, f"Booking #{booking.id} updated to {booking.get_status_display()}.")
        else:
            messages.error(request, "Invalid booking status.")
    return redirect('admin_dashboard:booking_management')

@admin_required
def category_management(request):
    """Manage service categories"""
    if request.method == 'POST':
        action = request.POST.get('action', '').strip()
        if action == 'add':
            name = request.POST.get('name', '').strip()
            description = request.POST.get('description', '').strip()
            icon = request.POST.get('icon', 'fas fa-tools').strip() or 'fas fa-tools'
            if not name:
                messages.error(request, "Category name is required.")
                return redirect('admin_dashboard:category_management')
            base_slug = slugify(name) or 'category'
            slug = base_slug
            suffix = 1
            while Category.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{suffix}"
                suffix += 1
            Category.objects.create(name=name, slug=slug, description=description, icon=icon, is_active=True)
            messages.success(request, "Category created successfully.")
            return redirect('admin_dashboard:category_management')

        if action == 'edit':
            category_id = request.POST.get('category_id')
            category = get_object_or_404(Category, id=category_id)
            name = request.POST.get('name', '').strip()
            description = request.POST.get('description', '').strip()
            icon = request.POST.get('icon', 'fas fa-tools').strip() or 'fas fa-tools'
            is_active = request.POST.get('is_active') == 'on'
            if not name:
                messages.error(request, "Category name is required.")
                return redirect('admin_dashboard:category_management')
            category.name = name
            category.description = description
            category.icon = icon
            category.is_active = is_active
            category.save()
            messages.success(request, "Category updated successfully.")
            return redirect('admin_dashboard:category_management')

        if action == 'delete':
            category_id = request.POST.get('category_id')
            category = get_object_or_404(Category, id=category_id)
            if category.services.exists():
                messages.error(request, "Cannot delete category that still has services.")
            else:
                category.delete()
                messages.success(request, "Category deleted successfully.")
            return redirect('admin_dashboard:category_management')

        if action == 'toggle_service':
            service_id = request.POST.get('service_id')
            service = get_object_or_404(Service, id=service_id)
            service.is_active = not service.is_active
            service.save(update_fields=['is_active', 'updated_at'])
            messages.success(request, f"Service '{service.title}' status updated.")
            return redirect('admin_dashboard:category_management')

    categories = Category.objects.annotate(service_count=Count('services'))
    selected_category = request.GET.get('category', '').strip()
    services = Service.objects.select_related('category', 'provider').order_by('-created_at')
    if selected_category:
        services = services.filter(category_id=selected_category)
    return render(request, 'admin/categories.html', {
        'categories': categories,
        'services': services[:50],
        'selected_category': selected_category,
    })

@admin_required
def block_user(request, user_id):
    """Block or Unblock a user"""
    user_to_block = get_object_or_404(User, id=user_id)
    if user_to_block.is_superuser:
        messages.error(request, "Cannot block a superuser.")
        return redirect('admin_dashboard:user_management')
    
    profile = user_to_block.profile
    profile.is_blocked = not profile.is_blocked
    profile.save()
    messages.success(request, f"User {user_to_block.username} status updated.")
    return redirect('admin_dashboard:user_management')

@admin_required
def delete_user(request, user_id):
    """Delete a user permanently"""
    user_to_delete = get_object_or_404(User, id=user_id)
    
    # Prevent deletion of superuser/admin accounts
    if user_to_delete.is_superuser:
        messages.error(request, "Cannot delete a superuser.")
        return redirect('admin_dashboard:user_management')
    
    # Prevent admin from deleting themselves
    if user_to_delete.id == request.user.id:
        messages.error(request, "You cannot delete your own account.")
        return redirect('admin_dashboard:user_management')
    
    username = user_to_delete.username
    user_to_delete.delete()
    messages.success(request, f"User '{username}' has been deleted successfully.")
    return redirect('admin_dashboard:user_management')
    
@admin_required
def financial_management(request):
    """Track platform revenue and payouts"""
    completed_bookings = Booking.objects.filter(status='completed')
    total_revenue = 0.0
    total_commission = 0.0
    for booking in Booking.objects.all():
        if _is_payment_captured(booking):
            amount = float(booking.total_amount or 0)
            total_revenue += amount
            total_commission += round(amount * 0.10, 2)
    
    return render(request, 'admin/finance.html', {
        'total_revenue': total_revenue,
        'total_commission': total_commission,
        'bookings': completed_bookings[:10]
    })

@admin_required
def support_center(request):
    """Resolve complaints and disputes"""
    status_filter = request.GET.get('status', '').strip()
    search = request.GET.get('q', '').strip()
    complaints = Complaint.objects.select_related('user', 'booking').order_by('-created_at')
    if status_filter:
        complaints = complaints.filter(status=status_filter)
    if search:
        complaints = complaints.filter(
            Q(subject__icontains=search) |
            Q(description__icontains=search) |
            Q(user__username__icontains=search)
        )
    return render(request, 'admin/support.html', {
        'complaints': complaints,
        'status_choices': Complaint.STATUS_CHOICES,
        'selected_status': status_filter,
        'search_query': search,
    })


@admin_required
def api_support_complaints(request):
    """Live API for support/dispute complaints list on admin panel."""
    status_filter = request.GET.get('status', '').strip()
    search = request.GET.get('q', '').strip()

    complaints = Complaint.objects.select_related('user', 'booking').order_by('-created_at')
    if status_filter:
        complaints = complaints.filter(status=status_filter)
    if search:
        complaints = complaints.filter(
            Q(subject__icontains=search) |
            Q(description__icontains=search) |
            Q(user__username__icontains=search)
        )

    data = []
    for complaint in complaints[:200]:
        data.append({
            'id': complaint.id,
            'subject': complaint.subject,
            'description': complaint.description,
            'status': complaint.status,
            'status_display': complaint.get_status_display(),
            'admin_notes': complaint.admin_notes or '',
            'username': complaint.user.username,
            'booking_id': complaint.booking.id if complaint.booking else None,
            'created_at': complaint.created_at.isoformat(),
            'updated_at': complaint.updated_at.isoformat(),
        })
    return JsonResponse({'success': True, 'count': len(data), 'complaints': data})


@admin_required
def update_complaint(request, complaint_id):
    """Update complaint status/notes from admin support page."""
    complaint = get_object_or_404(Complaint, id=complaint_id)
    if request.method == 'POST':
        status = request.POST.get('status', '').strip()
        admin_notes = request.POST.get('admin_notes', '').strip()
        valid_statuses = {choice[0] for choice in Complaint.STATUS_CHOICES}
        if status in valid_statuses:
            complaint.status = status
            complaint.admin_notes = admin_notes
            complaint.save(update_fields=['status', 'admin_notes', 'updated_at'])
            messages.success(request, f"Complaint #{complaint.id} updated.")
        else:
            messages.error(request, "Invalid complaint status.")
    return redirect('admin_dashboard:support_center')


@admin_required
def api_update_complaint(request, complaint_id):
    """Live update API for complaint status/admin notes."""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'POST required'}, status=405)

    complaint = get_object_or_404(Complaint, id=complaint_id)
    status = (request.POST.get('status') or '').strip()
    admin_notes = (request.POST.get('admin_notes') or '').strip()
    valid_statuses = {choice[0] for choice in Complaint.STATUS_CHOICES}

    if status not in valid_statuses:
        return JsonResponse({'success': False, 'error': 'Invalid complaint status'}, status=400)

    complaint.status = status
    complaint.admin_notes = admin_notes
    complaint.save(update_fields=['status', 'admin_notes', 'updated_at'])
    return JsonResponse({'success': True})

@admin_required
def promote_user(request, user_id):
    """Promote or demote a user to/from admin (staff-based)."""
    if not request.user.is_staff:
        messages.error(request, "Permission denied. Admin access required.")
        return redirect('admin_dashboard:user_management')
        
    user_to_change = get_object_or_404(User, id=user_id)
    if user_to_change == request.user:
        messages.error(request, "You cannot demote yourself.")
        return redirect('admin_dashboard:user_management')
        
    # Toggle staff status only (admin role is staff-based).
    new_status = not user_to_change.is_staff
    user_to_change.is_staff = new_status
    user_to_change.is_superuser = False
    user_to_change.save(update_fields=['is_staff', 'is_superuser'])
    
    status_text = "promoted to Admin" if new_status else "demoted to Customer"
    messages.success(request, f"User {user_to_change.username} has been {status_text}.")
    return redirect('admin_dashboard:user_management')

@admin_required
def promotions_manager(request):
    """Manage offers and UI banners"""
    if request.method == 'POST':
        action = request.POST.get('action', '').strip()
        if action == 'add':
            title = request.POST.get('title', '').strip()
            description = request.POST.get('description', '').strip()
            promo_code = request.POST.get('promo_code', '').strip() or None
            discount_percentage = int(request.POST.get('discount_percentage', '0') or 0)
            start_date_raw = request.POST.get('start_date', '').strip()
            end_date_raw = request.POST.get('end_date', '').strip()
            image = request.FILES.get('image')

            if not title or not description:
                messages.error(request, "Title and description are required.")
                return redirect('admin_dashboard:promotions_manager')
            if not image:
                messages.error(request, "Promotion image is required.")
                return redirect('admin_dashboard:promotions_manager')
            if discount_percentage < 0 or discount_percentage > 100:
                messages.error(request, "Discount percentage must be between 0 and 100.")
                return redirect('admin_dashboard:promotions_manager')

            start_dt = parse_datetime(start_date_raw) if start_date_raw else timezone.now()
            end_dt = parse_datetime(end_date_raw) if end_date_raw else timezone.now()
            if start_dt is None or end_dt is None:
                messages.error(request, "Invalid start/end date format.")
                return redirect('admin_dashboard:promotions_manager')
            if timezone.is_naive(start_dt):
                start_dt = timezone.make_aware(start_dt, timezone.get_current_timezone())
            if timezone.is_naive(end_dt):
                end_dt = timezone.make_aware(end_dt, timezone.get_current_timezone())
            if end_dt <= start_dt:
                messages.error(request, "End date must be after start date.")
                return redirect('admin_dashboard:promotions_manager')

            Promotion.objects.create(
                title=title,
                description=description,
                image=image,
                promo_code=promo_code,
                discount_percentage=discount_percentage,
                is_active=True,
                start_date=start_dt,
                end_date=end_dt,
            )
            messages.success(request, "Promotion created.")
            return redirect('admin_dashboard:promotions_manager')

        if action == 'edit':
            promo_id = request.POST.get('promotion_id')
            promo = get_object_or_404(Promotion, id=promo_id)
            title = request.POST.get('title', '').strip()
            description = request.POST.get('description', '').strip()
            promo_code = request.POST.get('promo_code', '').strip() or None
            discount_percentage = int(request.POST.get('discount_percentage', promo.discount_percentage) or 0)
            start_date_raw = request.POST.get('start_date', '').strip()
            end_date_raw = request.POST.get('end_date', '').strip()

            if not title or not description:
                messages.error(request, "Title and description are required.")
                return redirect('admin_dashboard:promotions_manager')
            if discount_percentage < 0 or discount_percentage > 100:
                messages.error(request, "Discount percentage must be between 0 and 100.")
                return redirect('admin_dashboard:promotions_manager')

            start_dt = parse_datetime(start_date_raw) if start_date_raw else promo.start_date
            end_dt = parse_datetime(end_date_raw) if end_date_raw else promo.end_date
            if start_dt is None or end_dt is None:
                messages.error(request, "Invalid start/end date format.")
                return redirect('admin_dashboard:promotions_manager')
            if timezone.is_naive(start_dt):
                start_dt = timezone.make_aware(start_dt, timezone.get_current_timezone())
            if timezone.is_naive(end_dt):
                end_dt = timezone.make_aware(end_dt, timezone.get_current_timezone())
            if end_dt <= start_dt:
                messages.error(request, "End date must be after start date.")
                return redirect('admin_dashboard:promotions_manager')

            promo.title = title
            promo.description = description
            promo.promo_code = promo_code
            promo.discount_percentage = discount_percentage
            promo.start_date = start_dt
            promo.end_date = end_dt
            if request.FILES.get('image'):
                promo.image = request.FILES.get('image')
            promo.save()
            messages.success(request, "Promotion updated.")
            return redirect('admin_dashboard:promotions_manager')

        if action == 'toggle':
            promo_id = request.POST.get('promotion_id')
            promo = get_object_or_404(Promotion, id=promo_id)
            promo.is_active = not promo.is_active
            promo.save(update_fields=['is_active'])
            messages.success(request, f"Promotion '{promo.title}' status changed.")
            return redirect('admin_dashboard:promotions_manager')

        if action == 'delete':
            promo_id = request.POST.get('promotion_id')
            promo = get_object_or_404(Promotion, id=promo_id)
            promo.delete()
            messages.success(request, "Promotion deleted.")
            return redirect('admin_dashboard:promotions_manager')

    search = request.GET.get('q', '').strip()
    state = request.GET.get('state', '').strip()
    promotions = Promotion.objects.all().order_by('-created_at')
    if search:
        promotions = promotions.filter(Q(title__icontains=search) | Q(description__icontains=search) | Q(promo_code__icontains=search))
    if state == 'active':
        promotions = promotions.filter(is_active=True)
    elif state == 'inactive':
        promotions = promotions.filter(is_active=False)
    return render(request, 'admin/promotions.html', {
        'promotions': promotions,
        'search_query': search,
        'selected_state': state,
        'now': timezone.now(),
    })
