from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.core.models import Category, Service, ServiceProvider
from apps.provider.models import ServiceProvider as ProviderProfile


class ProviderApprovalVisibilityTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username='customer',
            email='customer@example.com',
            password='Password@123',
        )
        self.client.force_login(self.customer)
        self.category = Category.objects.create(name='Cleaning', slug='cleaning')

    def _create_provider(self, username, approved):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password='Password@123',
        )
        provider_profile = ProviderProfile.objects.create(
            user=user,
            phone='9999999999',
            address='Main Street',
            city='Rajkot',
            pincode='360001',
            business_name=f'{username.title()} Services',
            verification_status='approved' if approved else 'pending',
            is_verified=approved,
        )
        core_provider = ServiceProvider.objects.create(
            user=user,
            business_name=provider_profile.business_name,
            phone=provider_profile.phone,
            address=provider_profile.address,
            is_verified=approved,
            is_available=True,
        )
        service = Service.objects.create(
            title=f'{username.title()} Cleaning',
            slug=f'{username}-cleaning',
            description='Cleaning service',
            category=self.category,
            provider=core_provider,
            base_price=Decimal('250.00'),
            is_active=True,
            is_available=True,
        )
        return provider_profile, core_provider, service

    def test_unapproved_provider_hidden_from_user_provider_api(self):
        self._create_provider('pendingpro', approved=False)
        approved_profile, approved_core, approved_service = self._create_provider('approvedpro', approved=True)

        response = self.client.get(reverse('users:api_available_providers'))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        provider_names = [item['name'] for item in data['providers']]
        self.assertIn(approved_core.business_name, provider_names)
        self.assertNotIn('Pendingpro Services', provider_names)

    def test_unapproved_provider_hidden_from_service_detail(self):
        _, _, pending_service = self._create_provider('pendingdetail', approved=False)

        response = self.client.get(reverse('services:detail', args=[pending_service.id]))

        self.assertEqual(response.status_code, 404)
