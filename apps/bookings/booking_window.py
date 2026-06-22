from datetime import time, timedelta

from django.utils import timezone


BOOKING_START_TIME = time(7, 0)
BOOKING_END_TIME = time(21, 0)


def next_valid_booking_time(now=None):
    now = now or timezone.localtime()
    candidate = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0).time()
    if candidate < BOOKING_START_TIME:
        return BOOKING_START_TIME
    if candidate > BOOKING_END_TIME:
        return BOOKING_END_TIME
    return candidate


def validate_booking_window(booking_date, booking_time, now=None):
    now = now or timezone.localtime()
    today = timezone.localdate()

    if booking_date < today:
        return "Booking date cannot be in the past."

    if booking_time < BOOKING_START_TIME or booking_time > BOOKING_END_TIME:
        return "Booking time must be between 07:00 and 21:00."

    if booking_date == today:
        current_time = now.time().replace(second=0, microsecond=0)
        if booking_time <= current_time:
            return "For today, booking time must be later than the current time."

    return ""
