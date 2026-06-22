from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Category, Service, ServiceProvider as CoreServiceProvider
from apps.provider.models import ServiceProvider as ProviderProfile


class BookingWindowTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username='customer',
            email='customer@example.com',
            password='Password@123',
        )
        provider_user = User.objects.create_user(
            username='provider',
            email='provider@example.com',
            password='Password@123',
        )
        ProviderProfile.objects.create(
            user=provider_user,
            phone='9999999999',
            address='Main Street',
            city='Rajkot',
            pincode='360001',
            business_name='Approved Provider',
            verification_status='approved',
            is_verified=True,
            is_active=True,
        )
        self.provider = CoreServiceProvider.objects.create(
            user=provider_user,
            business_name='Approved Provider',
            phone='9999999999',
            address='Main Street',
            is_verified=True,
            is_available=True,
        )
        category = Category.objects.create(name='Cleaning', slug='cleaning-window')
        self.service = Service.objects.create(
            title='Home Cleaning',
            slug='home-cleaning-window',
            description='Cleaning service',
            category=category,
            provider=self.provider,
            base_price=Decimal('500.00'),
            is_active=True,
            is_available=True,
        )
        self.client.force_login(self.customer)

    def test_booking_api_rejects_past_date(self):
        yesterday = timezone.localdate() - timedelta(days=1)

        response = self.client.post(
            reverse('bookings:api_create_booking'),
            {
                'service_id': self.service.id,
                'provider_id': self.provider.id,
                'booking_date': yesterday.isoformat(),
                'booking_time': '10:00',
                'address': 'Customer Address',
                'payment_method': 'cash',
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'Booking date cannot be in the past.')

    def test_booking_api_rejects_time_outside_booking_window(self):
        tomorrow = timezone.localdate() + timedelta(days=1)

        response = self.client.post(
            reverse('bookings:api_create_booking'),
            {
                'service_id': self.service.id,
                'provider_id': self.provider.id,
                'booking_date': tomorrow.isoformat(),
                'booking_time': '06:00',
                'address': 'Customer Address',
                'payment_method': 'cash',
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'Booking time must be between 07:00 and 21:00.')
