from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import StatementImport


class GuestStatementUploadTests(TestCase):
    def tearDown(self):
        for statement in StatementImport.objects.all():
            statement.uploaded_file.delete(save=False)
        super().tearDown()

    def test_guest_can_upload_view_and_delete_private_statement(self):
        upload_url = reverse('statements:upload')
        response = self.client.post(upload_url, {
            'institution': StatementImport.Institution.OPAY,
            'statement_file': SimpleUploadedFile(
                'wallet-export.csv',
                b'date,amount,description\n2025-01-01,500,Transfer\n',
                content_type='text/csv',
            ),
        })

        statement = StatementImport.objects.get()
        self.assertRedirects(
            response,
            reverse('statements:detail', kwargs={'pk': statement.pk}),
        )
        self.assertEqual(statement.status, StatementImport.Status.UPLOADED)
        self.assertEqual(statement.institution, StatementImport.Institution.OPAY)
        self.assertEqual(statement.file_format, 'csv')
        self.assertEqual(statement.size_bytes, len(b'date,amount,description\n2025-01-01,500,Transfer\n'))
        self.assertTrue(statement.uploaded_file.storage.exists(statement.uploaded_file.name))
        self.assertNotEqual(statement.guest_session_hash, self.client.session.session_key)
        with self.assertRaises(ValueError):
            statement.uploaded_file.url

        detail_url = reverse('statements:detail', kwargs={'pk': statement.pk})
        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, 'wallet-export.csv')
        self.assertNotContains(detail_response, statement.uploaded_file.name)
        private_file_url = f'/_private-statement-files/{statement.uploaded_file.name}'
        self.assertEqual(self.client.get(private_file_url).status_code, 404)

        other_browser = self.client_class()
        self.assertEqual(other_browser.get(detail_url).status_code, 404)
        self.assertEqual(
            other_browser.post(
                reverse('statements:delete', kwargs={'pk': statement.pk})
            ).status_code,
            404,
        )

        delete_response = self.client.post(
            reverse('statements:delete', kwargs={'pk': statement.pk})
        )
        self.assertRedirects(delete_response, upload_url, fetch_redirect_response=False)
        self.assertFalse(StatementImport.objects.filter(pk=statement.pk).exists())
        self.assertFalse(statement.uploaded_file.storage.exists(statement.uploaded_file.name))
        self.assertContains(self.client.get(upload_url), 'Your statement upload has been deleted.')

    def test_rejects_unsupported_extension_and_invalid_file_signature(self):
        upload_url = reverse('statements:upload')
        unsupported = self.client.post(upload_url, {
            'institution': StatementImport.Institution.PALMPAY,
            'statement_file': SimpleUploadedFile('statement.exe', b'not a statement'),
        })
        self.assertEqual(unsupported.status_code, 200)
        self.assertContains(unsupported, 'Choose a CSV, PDF, or Excel')

        invalid_pdf = self.client.post(upload_url, {
            'institution': StatementImport.Institution.PALMPAY,
            'statement_file': SimpleUploadedFile('statement.pdf', b'plain text'),
        })
        self.assertEqual(invalid_pdf.status_code, 200)
        self.assertContains(invalid_pdf, 'does not look like a PDF')
        self.assertFalse(StatementImport.objects.exists())

    @override_settings(MAX_STATEMENT_UPLOAD_BYTES=1024 * 1024)
    def test_rejects_uploads_over_the_configured_size_limit(self):
        response = self.client.post(reverse('statements:upload'), {
            'institution': StatementImport.Institution.OPAY,
            'statement_file': SimpleUploadedFile(
                'statement.csv',
                b'x' * (1024 * 1024 + 1),
            ),
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Choose a file smaller than 1 MB.')
        self.assertFalse(StatementImport.objects.exists())

    def test_upload_page_is_public_and_linked_from_homepage(self):
        response = self.client.get(reverse('statements:upload'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'multipart/form-data')
        self.assertContains(response, 'no account needed')
        self.assertContains(self.client.get(reverse('home')), reverse('statements:upload'))
