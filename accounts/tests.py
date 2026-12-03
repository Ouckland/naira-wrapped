from django.contrib.auth import get_user_model
from django.test import TestCase


class UserModelTests(TestCase):
    def test_email_is_the_login_identifier(self):
        user_model = get_user_model()
        user = user_model.objects.create_user(
            email='person@example.com',
            password='test-password-123',
        )

        self.assertEqual(user_model.USERNAME_FIELD, 'email')
        self.assertEqual(user.email, 'person@example.com')
        self.assertTrue(user.check_password('test-password-123'))
