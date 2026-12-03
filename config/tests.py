from django.test import TestCase
from django.urls import reverse


class PublicLandingPageTests(TestCase):
    def test_homepage_is_public_and_shows_guest_first_message(self):
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'home.html')
        self.assertContains(response, 'No account needed to get started.')
