from django.test import TestCase
from django.urls import reverse


class PublicLandingPageTests(TestCase):
    def test_homepage_is_public_and_shows_guest_first_message(self):
        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'home.html')
        self.assertContains(response, 'No account required.')

    def test_homepage_has_a_selectable_palette_and_wrapped_preview(self):
        response = self.client.get(reverse('home'))
        content = response.content
        self.assertContains(response, 'data-theme-selector')
        self.assertContains(response, 'aria-label="Choose a color theme"')
        for palette in (b'paper', b'lagoon', b'orchid', b'citrus', b'night', b'coast'):
            self.assertEqual(content.count(b'data-theme-choice="' + palette + b'"'), 1)

        self.assertContains(response, 'class="preview-reel"')
        self.assertContains(response, 'Illustrative interface')
        self.assertContains(response, 'generic column matcher')

    def test_guest_pages_share_the_theme_palette(self):
        urls = (
            reverse('analytics:overview'),
            reverse('statements:upload'),
            reverse('wrapped:overview'),
        )
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                for palette in (b'paper', b'lagoon', b'orchid', b'citrus', b'night', b'coast'):
                    self.assertEqual(
                        response.content.count(b'data-theme-choice="' + palette + b'"'),
                        1,
                    )
                self.assertContains(response, 'data-menu-toggle')
                self.assertContains(response, 'class="site-nav"')
