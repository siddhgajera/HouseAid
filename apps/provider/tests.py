from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.bookings.models import Booking
from apps.core.models import Category, Service, ServiceProvider as CoreServiceProvider
from apps.provider.models import ServiceProvider


class ProviderApprovalWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='provideruser',
            email='provider@example.com',
            password='Password@123',
        )
        self.provider = ServiceProvider.objects.create(
            user=self.user,
            phone='9999999999',
            address='Main Street',
            city='Rajkot',
            pincode='360001',
            business_name='Pending Provider',
            verification_status='pending',
            is_verified=False,
        )
        self.core_provider = CoreServiceProvider.objects.create(
            user=self.user,
            business_name='Pending Provider',
            phone='9999999999',
            address='Main Street',
            is_verified=False,
            is_available=True,
        )
        customer = User.objects.create_user(
            username='customer',
            email='customer@example.com',
            password='Password@123',
        )
        category = Category.objects.create(name='Plumbing', slug='plumbing')
        service = Service.objects.create(
            title='Pipe Repair',
            slug='pipe-repair',
            description='Repair service',
            category=category,
            provider=self.core_provider,
            base_price=Decimal('400.00'),
            is_active=True,
            is_available=True,
        )
        self.booking = Booking.objects.create(
            customer=customer,
            service=service,
            provider=self.core_provider,
            booking_date='2026-03-15',
            booking_time='10:00',
            total_amount=Decimal('400.00'),
            address='Customer Address',
            status='pending',
        )
        self.client.force_login(self.user)

    def test_unapproved_provider_cannot_access_workflow_bookings(self):
        response = self.client.get(reverse('provider:api_provider_bookings'))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['count'], 0)
        self.assertIn('admin approves your KYC', data['message'])

    def test_unapproved_provider_cannot_update_booking_status(self):
        response = self.client.post(
            reverse('provider:api_update_booking_status', args=[self.booking.id]),
            {'status': 'accepted'},
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn('Admin approval is required', response.json()['error'])

    def test_provider_password_reset_updates_password(self):
        self.client.logout()

        response = self.client.post(
            reverse('provider:password_reset'),
            {
                'login_id': 'provider@example.com',
                'password': 'NewProvider@123',
                'confirm_password': 'NewProvider@123',
            },
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('provider:login'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('NewProvider@123'))

    def test_provider_password_reset_rejects_non_provider_account(self):
        self.client.logout()
        User.objects.create_user(
            username='normaluser',
            email='normal@example.com',
            password='Password@123',
        )

        response = self.client.post(
            reverse('provider:password_reset'),
            {
                'login_id': 'normal@example.com',
                'password': 'AnotherPass@123',
                'confirm_password': 'AnotherPass@123',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No service provider account found')
