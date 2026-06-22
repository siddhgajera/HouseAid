"""
Notification Views
"""
from datetime import datetime
from django.shortcuts import render
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.dateparse import parse_datetime


def _parse_iso(value):
    if not value:
        return None
    dt = parse_datetime(value)
    if dt is None:
        try:
            dt = datetime.fromisoformat(value)
        except Exception:
            return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _notification_read_state(request):
    read_ids = set(request.session.get('notification_read_ids', []))
    seen_at = _parse_iso(request.session.get('notification_seen_at'))
    return read_ids, seen_at


def _is_read(notification, read_ids, seen_at):
    if notification['id'] in read_ids:
        return True
    if seen_at and notification['created_at_dt'] <= seen_at:
        return True
    return False


def _build_notifications(request):
    from apps.bookings.models import Booking
    from apps.admin_dashboard.models import Complaint

    notifications = []
    read_ids, seen_at = _notification_read_state(request)

    bookings = Booking.objects.filter(customer=request.user).select_related('service').order_by('-updated_at')[:50]
    for booking in bookings:
        dt = booking.updated_at or booking.created_at or timezone.now()
        nid = f"booking-{booking.id}-{int(dt.timestamp())}"

        status_text = booking.get_status_display() if hasattr(booking, 'get_status_display') else str(booking.status).title()
        title = f"Booking {status_text}"
        message = f"{booking.service.title} is now {status_text.lower()}."
        icon = "fa-calendar-check"
        bg = "bg-green-50 text-green-600"
        if booking.status in {"cancelled", "rejected"}:
            icon = "fa-circle-xmark"
            bg = "bg-red-50 text-red-600"
        elif booking.status in {"pending"}:
            icon = "fa-hourglass-start"
            bg = "bg-yellow-50 text-yellow-600"
        elif booking.status in {"in_progress"}:
            icon = "fa-tools"
            bg = "bg-blue-50 text-blue-600"

        item = {
            "id": nid,
            "title": title,
            "message": message,
            "category": "bookings",
            "created_at": dt.isoformat(),
            "created_at_dt": dt,
            "icon": icon,
            "icon_bg_class": bg,
            "action_url": "/bookings/",
        }
        item["is_read"] = _is_read(item, read_ids, seen_at)
        notifications.append(item)

    for topup in request.session.get("wallet_topups", []):
        dt = _parse_iso(topup.get("created_at")) or timezone.now()
        amount = topup.get("amount", "0")
        ref_id = topup.get("ref_id", "")
        nid = f"wallet-topup-{ref_id or int(dt.timestamp())}"
        item = {
            "id": nid,
            "title": "Money Added to Wallet",
            "message": f"INR {amount} added successfully. Ref {ref_id or '-'}",
            "category": "payments",
            "created_at": dt.isoformat(),
            "created_at_dt": dt,
            "icon": "fa-wallet",
            "icon_bg_class": "bg-green-50 text-green-600",
            "action_url": "/payments/wallet/",
        }
        item["is_read"] = _is_read(item, read_ids, seen_at)
        notifications.append(item)

    for withdraw in request.session.get("wallet_withdrawals", []):
        dt = _parse_iso(withdraw.get("created_at")) or timezone.now()
        amount = withdraw.get("amount", "0")
        ref_id = withdraw.get("ref_id", "")
        nid = f"wallet-withdraw-{ref_id or int(dt.timestamp())}"
        item = {
            "id": nid,
            "title": "Withdrawal Processed",
            "message": f"INR {amount} withdrawn successfully. Ref {ref_id or '-'}",
            "category": "payments",
            "created_at": dt.isoformat(),
            "created_at_dt": dt,
            "icon": "fa-building-columns",
            "icon_bg_class": "bg-orange-50 text-orange-600",
            "action_url": "/payments/wallet/",
        }
        item["is_read"] = _is_read(item, read_ids, seen_at)
        notifications.append(item)

    # Notify user when admin reacts to support issues:
    # include complaints where status moved beyond pending or admin notes were added.
    reacted_complaints = Complaint.objects.filter(user=request.user).exclude(status='pending', admin_notes='').order_by('-updated_at')[:50]
    for complaint in reacted_complaints:
        dt = complaint.updated_at or complaint.created_at or timezone.now()
        nid = f"support-{complaint.id}-{int(dt.timestamp())}"
        status_text = complaint.get_status_display()

        if complaint.status == 'resolved':
            title = "Issue Resolved by Admin"
            icon = "fa-circle-check"
            bg = "bg-green-50 text-green-600"
        elif complaint.status == 'investigating':
            title = "Issue Under Investigation"
            icon = "fa-magnifying-glass"
            bg = "bg-blue-50 text-blue-600"
        elif complaint.status == 'closed':
            title = "Issue Closed by Admin"
            icon = "fa-lock"
            bg = "bg-gray-100 text-gray-600"
        else:
            title = f"Issue Updated: {status_text}"
            icon = "fa-life-ring"
            bg = "bg-indigo-50 text-indigo-600"

        notes_text = f" Admin note: {complaint.admin_notes}" if complaint.admin_notes else ""
        message = f"Your issue '{complaint.subject}' is {status_text.lower()}.{notes_text}"

        item = {
            "id": nid,
            "title": title,
            "message": message,
            "category": "support",
            "created_at": dt.isoformat(),
            "created_at_dt": dt,
            "icon": icon,
            "icon_bg_class": bg,
            "action_url": "/support/",
        }
        item["is_read"] = _is_read(item, read_ids, seen_at)
        notifications.append(item)

    notifications.sort(key=lambda x: x["created_at_dt"], reverse=True)
    return notifications


@login_required
def notification_list(request):
    """List all notifications"""
    return render(request, 'notifications/notifications.html')


@login_required
def api_notifications(request):
    tab = request.GET.get("tab", "all")
    notifications = _build_notifications(request)

    if tab == "unread":
        notifications = [n for n in notifications if not n["is_read"]]
    elif tab in {"bookings", "payments", "promos", "support"}:
        notifications = [n for n in notifications if n["category"] == tab]

    unread_count = sum(1 for n in _build_notifications(request) if not n["is_read"])
    payload = []
    for item in notifications:
        row = dict(item)
        row.pop("created_at_dt", None)
        payload.append(row)

    return JsonResponse({
        "success": True,
        "tab": tab,
        "count": len(payload),
        "unread_count": unread_count,
        "notifications": payload,
    })


@login_required
@require_POST
def mark_all_read(request):
    """Mark all notifications as read"""
    request.session['notification_seen_at'] = timezone.now().isoformat()
    request.session['notification_read_ids'] = []
    request.session['dashboard_notifications_seen_at'] = timezone.now().isoformat()
    request.session.modified = True
    return JsonResponse({'success': True})


@login_required
@require_POST
def mark_as_read(request, notification_id=None):
    """Mark single notification as read"""
    nid = request.POST.get("notification_id") or str(notification_id or "")
    if not nid:
        return JsonResponse({"success": False, "error": "notification_id required"}, status=400)
    read_ids = request.session.get("notification_read_ids", [])
    if nid not in read_ids:
        read_ids.append(nid)
    request.session["notification_read_ids"] = read_ids
    request.session.modified = True
    return JsonResponse({'success': True, 'notification_id': nid})
