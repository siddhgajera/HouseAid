from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class AccountsAuthTests(TestCase):
    def test_register_requires_matching_password_confirmation(self):
        response = self.client.post(
            reverse('users:register'),
            {
                'full_name': 'Mismatch User',
                'email': 'mismatch@example.com',
                'phone': '9999999999',
                'password': 'ValidPass@123',
                'confirm_password': 'DifferentPass@123',
            },
            follow=True,
        )

        self.assertContains(response, "Passwords do not match.")
        self.assertFalse(User.objects.filter(email='mismatch@example.com').exists())

    def test_login_explains_when_account_has_no_usable_password(self):
        user = User.objects.create(username='nopassword', email='nopassword@example.com')
        user.set_unusable_password()
        user.save(update_fields=['password'])

        response = self.client.post(
            reverse('users:login'),
            {
                'email': 'nopassword@example.com',
                'password': 'Anything@123',
            },
            follow=True,
        )

        self.assertContains(response, "does not have a password set yet")

    def test_register_and_login_with_password_based_account(self):
        register_response = self.client.post(
            reverse('users:register'),
            {
                'full_name': 'Normal User',
                'email': 'normal@example.com',
                'phone': '9999999999',
                'password': 'ValidPass@123',
                'confirm_password': 'ValidPass@123',
            },
            follow=False,
        )

        self.assertEqual(register_response.status_code, 302)
        self.assertEqual(register_response['Location'], reverse('users:dashboard'))

        self.client.logout()
        login_response = self.client.post(
            reverse('users:login'),
            {
                'email': 'normal@example.com',
                'password': 'ValidPass@123',
            },
            follow=False,
        )

        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_response['Location'], reverse('users:dashboard'))

    def test_password_reset_updates_password_for_existing_user(self):
        user = User.objects.create_user(
            username='resetuser',
            email='reset@example.com',
            password='OldPass@123',
        )

        response = self.client.post(
            reverse('users:password_reset'),
            {
                'email': 'reset@example.com',
                'password': 'NewPass@123',
                'confirm_password': 'NewPass@123',
            },
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('users:login'))
        user.refresh_from_db()
        self.assertTrue(user.check_password('NewPass@123'))
