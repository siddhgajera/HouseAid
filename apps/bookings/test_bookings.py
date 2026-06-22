
import pytest
from apps.bookings.models import Booking
from apps.core.models import Service, ServiceProvider
from django.contrib.auth.models import User
from django.utils import timezone

@pytest.mark.django_db
def test_booking_creation():
    # Create a user for the customer
    customer_user = User.objects.create_user(username='customer', password='password')
    
    # Create a user for the provider
    provider_user = User.objects.create_user(username='provider', password='password')

    # Create a ServiceProvider instance
    provider = ServiceProvider.objects.create(
        user=provider_user,
        business_name='Test Provider',
        phone='1234567890',
        address='123 Test St',
        city='Testville',
        is_verified=True
    )
    
    # Create a Service instance
    service = Service.objects.create(
        title='Test Service',
        description='A service for testing.',
        base_price=100.00,
        provider=provider
    )
    
    # Create a booking
    booking = Booking.objects.create(
        customer=customer_user,
        service=service,
        provider=provider,
        booking_date=timezone.now().date(),
        booking_time=timezone.now().time(),
        total_amount=100.00,
        address='123 Test St'
    )
    
    assert booking.pk is not None, "Booking should be created and have a primary key"
    assert booking.status == 'pending', "Default status should be 'pending'"
    assert str(booking) == f"Booking #{booking.id} - {service.title} (pending)", "String representation should be correct"

@pytest.mark.django_db
def test_booking_status_properties():
    # Create necessary instances as in test_booking_creation
    customer_user = User.objects.create_user(username='customer2', password='password')
    provider_user = User.objects.create_user(username='provider2', password='password')
    provider = ServiceProvider.objects.create(user=provider_user, business_name='Test Provider 2')
    service = Service.objects.create(title='Test Service 2', base_price=50.00, provider=provider)
    
    # Create a booking
    booking = Booking.objects.create(
        customer=customer_user,
        service=service,
        provider=provider,
        booking_date=timezone.now().date(),
        booking_time=timezone.now().time(),
        total_amount=50.00,
        address='456 Test Ave'
    )
    
    # Test initial state (pending)
    assert booking.status == 'pending'
    assert booking.can_accept is True, "Should be able to accept a 'pending' booking"
    assert booking.can_cancel is True, "Should be able to cancel a 'pending' booking"
    
    # Test 'accepted' state
    booking.status = 'accepted'
    booking.save()
    assert booking.can_accept is False, "Should not be able to accept an 'accepted' booking"
    assert booking.can_cancel is True, "Should be able to cancel an 'accepted' booking"
    
    # Test 'in_progress' state
    booking.status = 'in_progress'
    booking.save()
    assert booking.can_accept is False, "Should not be able to accept an 'in_progress' booking"
    assert booking.can_cancel is True, "Should be able to cancel an 'in_progress' booking"
    
    # Test 'completed' state
    booking.status = 'completed'
    booking.save()
    assert booking.can_accept is False, "Should not be able to accept a 'completed' booking"
    assert booking.can_cancel is False, "Should not be able to cancel a 'completed' booking"
    
    # Test 'cancelled' state
    booking.status = 'cancelled'
    booking.save()
    assert booking.can_accept is False, "Should not be able to accept a 'cancelled' booking"
    assert booking.can_cancel is False, "Should not be able to cancel a 'cancelled' booking"
    
    # Test 'rejected' state
    booking.status = 'rejected'
    booking.save()
    assert booking.can_accept is False, "Should not be able to accept a 'rejected' booking"
    assert booking.can_cancel is False, "Should not be able to cancel a 'rejected' booking"
