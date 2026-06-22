"""
Support Views
"""
from django.shortcuts import render
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from apps.admin_dashboard.models import Complaint
from apps.bookings.models import Booking


@login_required
def help_page(request):
    """Help & Support page"""
    return render(request, 'support/help.html')


@login_required
def api_my_issues(request):
    """User's support issues list"""
    complaints = Complaint.objects.filter(user=request.user).select_related('booking').order_by('-created_at')
    issues = []
    for item in complaints:
        issues.append({
            'id': item.id,
            'subject': item.subject,
            'description': item.description,
            'status': item.status,
            'status_display': item.get_status_display(),
            'admin_notes': item.admin_notes or '',
            'booking_id': item.booking.id if item.booking else None,
            'created_at': item.created_at.isoformat(),
            'updated_at': item.updated_at.isoformat(),
        })
    return JsonResponse({'success': True, 'issues': issues, 'count': len(issues)})


@login_required
@require_POST
def api_create_issue(request):
    """Create a new support issue"""
    subject = (request.POST.get('subject') or '').strip()
    description = (request.POST.get('description') or '').strip()
    booking_id = (request.POST.get('booking_id') or '').strip()

    if len(subject) < 5:
        return JsonResponse({'success': False, 'error': 'Subject must be at least 5 characters.'}, status=400)
    if len(description) < 10:
        return JsonResponse({'success': False, 'error': 'Description must be at least 10 characters.'}, status=400)

    booking = None
    if booking_id:
        try:
            booking = Booking.objects.get(id=int(booking_id), customer=request.user)
        except Exception:
            return JsonResponse({'success': False, 'error': 'Invalid booking id.'}, status=400)

    complaint = Complaint.objects.create(
        user=request.user,
        booking=booking,
        subject=subject,
        description=description,
        status='pending',
    )
    return JsonResponse({'success': True, 'issue_id': complaint.id})


@login_required
def contact(request):
    """Backward compatibility route: render help page."""
    return render(request, 'support/help.html')


@login_required
def live_chat(request):
    """Fallback: render help page for now."""
    return render(request, 'support/help.html')
