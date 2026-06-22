from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.provider.models import ServiceProvider


class AdminUserManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='adminuser',
            email='admin@example.com',
            password='Password@123',
            is_staff=True,
        )
        self.client.force_login(self.admin)

    def test_service_provider_is_labeled_as_provider_in_user_management(self):
        user = User.objects.create_user(
            username='vignesh',
            email='vignesh@example.com',
            password='Password@123',
        )
        ServiceProvider.objects.create(
            user=user,
            phone='9999999999',
            address='Main Street',
            city='Rajkot',
            pincode='360001',
            business_name='Vignesh Services',
        )

        response = self.client.get(reverse('admin_dashboard:user_management'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'vignesh')
        self.assertContains(response, 'Service Provider')

    def test_regular_user_is_labeled_as_user_in_user_management(self):
        User.objects.create_user(
            username='simpleuser',
            email='simple@example.com',
            password='Password@123',
        )

        response = self.client.get(reverse('admin_dashboard:user_management'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'simpleuser')
        self.assertContains(response, '>User<', html=False)
