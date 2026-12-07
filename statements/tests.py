from io import BytesIO
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from .models import StatementImport
from .parsers.base import ParserError
from .parsers.tabular import _parse_rows
from transactions.models import Transaction


class GuestStatementUploadTests(TestCase):
    def tearDown(self):
        for statement in StatementImport.objects.all():
            statement.uploaded_file.delete(save=False)
        super().tearDown()

    def upload_csv(self, content, filename='wallet-export.csv'):
        response = self.client.post(reverse('statements:upload'), {
            'institution': StatementImport.Institution.OPAY,
            'statement_file': SimpleUploadedFile(
                filename,
                content.encode('utf-8'),
                content_type='text/csv',
            ),
        })
        self.assertEqual(response.status_code, 302)
        return StatementImport.objects.get(
            pk=response['Location'].strip('/').split('/')[-2],
        )

    def process(self, statement):
        return self.client.post(
            reverse('statements:process', kwargs={'pk': statement.pk}),
        )

    def confirm(self, statement):
        return self.client.post(
            reverse('statements:confirm', kwargs={'pk': statement.pk}),
        )

    def test_upload_form_controls_have_accessible_hints(self):
        response = self.client.get(reverse('statements:upload'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="select-control"')
        self.assertContains(response, 'aria-describedby="statement-file-hint"')
        self.assertContains(response, 'id="statement-file-hint"')
        self.assertContains(response, 'data-upload-status')
        self.assertContains(response, 'data-menu-toggle')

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
            reverse('statements:unravel', kwargs={'pk': statement.pk}),
        )
        self.assertEqual(statement.status, StatementImport.Status.UPLOADED)
        self.assertEqual(statement.institution, StatementImport.Institution.OPAY)
        self.assertEqual(statement.file_format, 'csv')
        self.assertEqual(statement.size_bytes, len(b'date,amount,description\n2025-01-01,500,Transfer\n'))
        self.assertTrue(statement.uploaded_file.storage.exists(statement.uploaded_file.name))
        self.assertNotEqual(statement.guest_session_hash, self.client.session.session_key)
        unravel_response = self.client.get(
            reverse('statements:unravel', kwargs={'pk': statement.pk}),
        )
        self.assertEqual(unravel_response.status_code, 200)
        self.assertIn('no-store', unravel_response['Cache-Control'])
        self.assertContains(unravel_response, 'data-theme-selector')
        with self.assertRaises(ValueError):
            statement.uploaded_file.url

        detail_url = reverse('statements:detail', kwargs={'pk': statement.pk})
        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, 'data-theme-selector')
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

    def test_rejects_unsupported_extensions_including_pdf(self):
        upload_url = reverse('statements:upload')
        unsupported = self.client.post(upload_url, {
            'institution': StatementImport.Institution.PALMPAY,
            'statement_file': SimpleUploadedFile('statement.exe', b'not a statement'),
        })
        self.assertEqual(unsupported.status_code, 200)
        self.assertContains(unsupported, 'Choose a CSV or Excel')

        pdf = self.client.post(upload_url, {
            'institution': StatementImport.Institution.PALMPAY,
            'statement_file': SimpleUploadedFile('statement.pdf', b'%PDF-not-parsed'),
        })
        self.assertEqual(pdf.status_code, 200)
        self.assertContains(pdf, 'PDF extraction is not supported yet')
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

    def test_statement_is_previewed_then_only_confirmed_transactions_are_imported(self):
        statement = self.upload_csv(
            'date,description,amount,direction,reference,balance\n'
            '2025-01-01,Groceries,500,debit,TX-001,9500\n'
        )

        response = self.process(statement)

        self.assertRedirects(
            response,
            reverse('statements:detail', kwargs={'pk': statement.pk}),
        )
        statement.refresh_from_db()
        transaction = Transaction.objects.get(statement=statement)
        self.assertEqual(statement.status, StatementImport.Status.PREVIEW)
        self.assertEqual(statement.parsed_transaction_count, 1)
        self.assertEqual(transaction.amount, Decimal('500'))
        self.assertEqual(transaction.direction, Transaction.Direction.DEBIT)
        self.assertFalse(transaction.is_confirmed)
        self.assertContains(
            self.client.get(response['Location']),
            'Confirm transactions',
        )

        self.confirm(statement)
        statement.refresh_from_db()
        transaction.refresh_from_db()
        self.assertEqual(statement.status, StatementImport.Status.IMPORTED)
        self.assertEqual(statement.imported_transaction_count, 1)
        self.assertTrue(transaction.is_confirmed)

        statement.uploaded_file.delete(save=False)
        statement.delete()
        self.assertFalse(Transaction.objects.filter(pk=transaction.pk).exists())

    def test_upload_unravels_then_auto_confirms_valid_rows_and_shows_analytics(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Bus fare,500,debit\n'
            '2025-01-02,,200,debit\n'
        )

        response = self.client.post(
            reverse('statements:process', kwargs={'pk': statement.pk}),
            {'auto_confirm': '1'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()['redirect_url'],
            reverse('analytics:overview'),
        )
        statement.refresh_from_db()
        self.assertEqual(statement.status, StatementImport.Status.IMPORTED)
        self.assertEqual(statement.imported_transaction_count, 1)
        self.assertEqual(statement.rejected_row_count, 1)
        transaction = Transaction.objects.get(statement=statement)
        self.assertTrue(transaction.is_confirmed)
        analytics_response = self.client.get(reverse('analytics:overview'))
        self.assertContains(analytics_response, '1 statement row could not be read')
        self.assertContains(
            analytics_response,
            reverse('statements:detail', kwargs={'pk': statement.pk}),
        )

    def test_unravel_and_statement_details_are_private_to_the_uploading_guest(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Bus fare,500,debit\n'
        )
        another_browser = self.client_class()

        self.assertEqual(
            another_browser.get(
                reverse('statements:unravel', kwargs={'pk': statement.pk}),
            ).status_code,
            404,
        )

    def test_auto_unravel_routes_unreadable_statement_to_errors(self):
        statement = self.upload_csv('Memo,Value\nLunch,500\n')

        response = self.client.post(
            reverse('statements:process', kwargs={'pk': statement.pk}),
            {'auto_confirm': '1'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        statement.refresh_from_db()
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.json()['redirect_url'],
            reverse('statements:detail', kwargs={'pk': statement.pk}),
        )
        self.assertEqual(statement.status, StatementImport.Status.FAILED)
        self.assertFalse(
            Transaction.objects.filter(
                statement=statement,
                is_confirmed=True,
            ).exists(),
        )

    def test_preview_keeps_valid_rows_and_reports_rejected_rows(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Bus fare,500,debit\n'
            '2025-01-02,,200,debit\n'
        )

        self.process(statement)

        statement.refresh_from_db()
        self.assertEqual(statement.status, StatementImport.Status.PREVIEW)
        self.assertEqual(statement.parsed_transaction_count, 1)
        self.assertEqual(statement.rejected_row_count, 1)
        self.assertEqual(statement.validation_errors[0]['row'], 3)
        self.assertContains(
            self.client.get(reverse('statements:detail', kwargs={'pk': statement.pk})),
            'Description is missing.',
        )

    def test_parser_marks_only_rows_with_an_explicit_time(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Date only,100,debit\n'
            '2025-01-02 22:15:00,Evening transaction,200,debit\n'
            '2025-01-03T00:00:00,Explicit midnight,300,debit\n'
        )

        self.process(statement)

        self.assertEqual(
            list(
                Transaction.objects.filter(statement=statement)
                .order_by('source_row')
                .values_list('has_time', flat=True)
            ),
            [False, True, True],
        )

    def test_guest_can_override_category_and_display_name_without_changing_source_data(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Shoprite groceries,500,debit\n'
        )
        self.process(statement)
        transaction = Transaction.objects.get(statement=statement)
        original_date = transaction.transaction_date
        update_url = reverse('transactions:update', kwargs={'pk': transaction.pk})

        self.assertEqual(transaction.category, Transaction.Category.FOOD)
        self.assertEqual(
            transaction.category_source,
            Transaction.CategorySource.RULE,
        )
        response = self.client.post(update_url, {
            'category': Transaction.Category.TRANSPORT,
            'display_description': 'Airport ride',
            'amount': '1.00',
            'page': '1',
        })

        self.assertRedirects(
            response,
            reverse('statements:detail', kwargs={'pk': statement.pk}),
        )
        transaction.refresh_from_db()
        self.assertEqual(transaction.category, Transaction.Category.TRANSPORT)
        self.assertEqual(
            transaction.category_source,
            Transaction.CategorySource.MANUAL,
        )
        self.assertEqual(transaction.display_description, 'Airport ride')
        self.assertEqual(transaction.description, 'Shoprite groceries')
        self.assertEqual(transaction.amount, Decimal('500'))
        self.assertEqual(transaction.transaction_date, original_date)
        self.assertContains(
            self.client.get(response['Location']),
            'Bank: Shoprite groceries',
        )

        self.confirm(statement)
        transaction.refresh_from_db()
        self.assertEqual(transaction.category, Transaction.Category.TRANSPORT)
        self.assertTrue(transaction.is_confirmed)
        self.client.post(update_url, {
            'category': Transaction.Category.FOOD,
            'display_description': 'Groceries',
        })
        transaction.refresh_from_db()
        self.assertEqual(transaction.category, Transaction.Category.FOOD)
        self.assertEqual(transaction.display_description, 'Groceries')

    def test_correction_is_scoped_to_guest_and_rejects_invalid_categories(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Unknown merchant,500,debit\n'
        )
        self.process(statement)
        transaction = Transaction.objects.get(statement=statement)
        update_url = reverse('transactions:update', kwargs={'pk': transaction.pk})

        other_browser = self.client_class()
        self.assertEqual(
            other_browser.post(update_url, {
                'category': Transaction.Category.FOOD,
                'display_description': '',
            }).status_code,
            404,
        )
        response = self.client.post(update_url, {
            'category': 'not-a-category',
            'display_description': 'Changed',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response['Location'],
            reverse('statements:detail', kwargs={'pk': statement.pk}),
        )
        transaction.refresh_from_db()
        self.assertEqual(transaction.category, Transaction.Category.UNCATEGORIZED)
        self.assertEqual(transaction.display_description, '')
        self.assertContains(
            self.client.get(response['Location']),
            'Could not save your correction',
        )

    def test_parser_accepts_trailing_decimal_zeroes_and_rejects_overflow(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Small amount,ngn 1.230,debit\n'
            '2025-01-02,Large amount,10000000000000000,debit\n'
        )

        self.process(statement)

        statement.refresh_from_db()
        self.assertEqual(statement.parsed_transaction_count, 1)
        self.assertEqual(statement.rejected_row_count, 1)
        self.assertEqual(
            Transaction.objects.get(statement=statement).amount,
            Decimal('1.23'),
        )
        self.assertIn('too large', statement.validation_errors[0]['message'])

    def test_parser_enforces_row_limit_after_header(self):
        header = ('date', 'description', 'amount', 'direction')
        first_row = ('2025-01-01', 'One', '1', 'debit')
        second_row = ('2025-01-02', 'Two', '2', 'debit')

        with patch('statements.parsers.tabular.MAX_ROWS', 1):
            self.assertEqual(len(_parse_rows([header, first_row]).transactions), 1)
            with self.assertRaises(ParserError):
                _parse_rows([header, first_row, second_row])

    def test_duplicate_detection_requires_reference_date_and_amount_match(self):
        original = self.upload_csv(
            'date,description,amount,direction,reference\n'
            '2025-01-01,Transfer,500,debit,TX-001\n'
        )
        self.process(original)
        self.confirm(original)

        duplicate = self.upload_csv(
            'date,description,amount,direction,reference\n'
            '2025-01-01,Transfer copy,500,debit,TX-001\n'
        )
        self.process(duplicate)
        changed_amount = self.upload_csv(
            'date,description,amount,direction,reference\n'
            '2025-01-01,Transfer,501,debit,TX-001\n'
        )
        self.process(changed_amount)

        duplicate_transaction = Transaction.objects.get(statement=duplicate)
        self.assertTrue(duplicate_transaction.is_duplicate)
        self.assertFalse(
            Transaction.objects.get(statement=changed_amount).is_duplicate
        )
        self.assertEqual(
            self.client.post(
                reverse(
                    'transactions:update',
                    kwargs={'pk': duplicate_transaction.pk},
                ),
                {
                    'category': Transaction.Category.FOOD,
                    'display_description': 'Not included',
                },
            ).status_code,
            404,
        )

    def test_xlsx_statement_is_supported(self):
        workbook = Workbook()
        worksheet = workbook.worksheets[0]
        worksheet.append(['Date', 'Description', 'Amount', 'Direction'])
        worksheet.append(['2025-01-01', 'Airtime', 100, 'Debit'])
        content = BytesIO()
        workbook.save(content)
        statement_response = self.client.post(reverse('statements:upload'), {
            'institution': StatementImport.Institution.PALMPAY,
            'statement_file': SimpleUploadedFile(
                'wallet-export.xlsx',
                content.getvalue(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            ),
        })
        statement = StatementImport.objects.get(
            pk=statement_response['Location'].strip('/').split('/')[-2],
        )

        self.process(statement)

        statement.refresh_from_db()
        self.assertEqual(statement.status, StatementImport.Status.PREVIEW)
        self.assertEqual(
            Transaction.objects.get(statement=statement).amount,
            Decimal('100'),
        )

    def test_opay_xlsx_treats_double_dash_as_empty_split_amount(self):
        workbook = Workbook()
        worksheet = workbook.worksheets[0]
        worksheet.append(['Wallet Account Statement'])
        worksheet.append(['Account Type', 'Wallet Account'])
        worksheet.append([])
        worksheet.append([
            'Trans. Date',
            'Value Date',
            'Description',
            'Debit(₦)',
            'Credit(₦)',
            'Balance After(₦)',
            'Channel',
            'Transaction Reference',
        ])
        worksheet.append([
            '01 Dec 2026 00:52:46',
            '01 Dec 2026',
            'Transfer to wallet',
            '4,900.00',
            '--',
            '0.00',
            'Mobile',
            'SYNTHETIC-DEBIT',
        ])
        worksheet.append([
            '01 Dec 2026 06:23:33',
            '01 Dec 2026',
            'Transfer from wallet',
            '--',
            '1,575.00',
            '1,575.00',
            'Mobile',
            'SYNTHETIC-CREDIT',
        ])
        content = BytesIO()
        workbook.save(content)
        upload_response = self.client.post(reverse('statements:upload'), {
            'institution': StatementImport.Institution.OPAY,
            'statement_file': SimpleUploadedFile(
                'opay-export.xlsx',
                content.getvalue(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            ),
        })
        statement = StatementImport.objects.get(
            pk=upload_response['Location'].strip('/').split('/')[-2],
        )

        self.process(statement)

        statement.refresh_from_db()
        transactions = list(
            Transaction.objects.filter(statement=statement).order_by('source_row'),
        )
        self.assertEqual(statement.status, StatementImport.Status.PREVIEW)
        self.assertEqual(statement.parsed_transaction_count, 2)
        self.assertEqual(statement.rejected_row_count, 0)
        self.assertEqual(
            [(transaction.amount, transaction.direction) for transaction in transactions],
            [
                (Decimal('4900.00'), Transaction.Direction.DEBIT),
                (Decimal('1575.00'), Transaction.Direction.CREDIT),
            ],
        )

    def test_expired_uploads_and_files_are_purged(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Bus fare,500,debit\n'
        )
        uploaded_file_name = statement.uploaded_file.name
        storage = statement.uploaded_file.storage
        StatementImport.objects.filter(pk=statement.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        call_command('purge_expired_statements')

        self.assertFalse(StatementImport.objects.filter(pk=statement.pk).exists())
        self.assertFalse(storage.exists(uploaded_file_name))

    def test_statement_processing_is_one_time_and_requires_post(self):
        statement = self.upload_csv(
            'date,description,amount,direction\n'
            '2025-01-01,Bus fare,500,debit\n'
        )
        process_url = reverse('statements:process', kwargs={'pk': statement.pk})

        self.assertEqual(self.client.get(process_url).status_code, 405)
        self.process(statement)
        repeated = self.process(statement)
        self.assertRedirects(
            repeated,
            reverse('statements:detail', kwargs={'pk': statement.pk}),
        )
        self.assertEqual(Transaction.objects.filter(statement=statement).count(), 1)

    def test_unrecognized_columns_produce_visible_failed_state(self):
        statement = self.upload_csv('Memo,Value\nLunch,500\n')

        self.process(statement)

        statement.refresh_from_db()
        self.assertEqual(statement.status, StatementImport.Status.FAILED)
        self.assertIn('Could not find transaction date', statement.processing_error)
        self.assertContains(
            self.client.get(reverse('statements:detail', kwargs={'pk': statement.pk})),
            'Could not find transaction date',
        )
