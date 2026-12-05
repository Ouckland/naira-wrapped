from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from statements.models import StatementImport
from statements.services import confirm_statement, process_statement
from transactions.models import Transaction

from .services import build_guest_insights


class GuestInsightsTests(TestCase):
    def tearDown(self):
        for statement in StatementImport.objects.all():
            statement.uploaded_file.delete(save=False)
        super().tearDown()

    def create_imported_statement(self):
        response = self.client.post(reverse('statements:upload'), {
            'institution': StatementImport.Institution.OPAY,
            'statement_file': SimpleUploadedFile(
                'sample.csv',
                (
                    b'date,description,amount,direction,currency,reference\n'
                    b'2025-01-05,Shoprite groceries,500,debit,NGN,FOOD-1\n'
                    b'2025-01-20,Salary payroll,1000,credit,NGN,SALARY-1\n'
                    b'2025-02-05,Transfer to wallet,300,debit,NGN,TRANSFER-1\n'
                    b'2025-02-10,Uber trip,200,debit,NGN,RIDE-1\n'
                    b'2025-02-20,Shoprite groceries,20,debit,USD,USD-1\n'
                    b'2025-02-21,Salary payroll,50,credit,USD,USD-2\n'
                    b'2025-01-05,Shoprite groceries,500,debit,NGN,FOOD-1\n'
                ),
                content_type='text/csv',
            ),
        })
        statement = StatementImport.objects.get(
            pk=response['Location'].strip('/').split('/')[-2],
        )
        process_statement(statement)
        confirm_statement(statement)
        return statement

    @staticmethod
    def create_statement(guest_hash, *, status, expires_at=None):
        return StatementImport.objects.create(
            guest_session_hash=guest_hash,
            institution=StatementImport.Institution.OPAY,
            original_filename='synthetic.csv',
            file_format='csv',
            uploaded_file='',
            size_bytes=1,
            status=status,
            expires_at=expires_at or timezone.now() + timedelta(days=2),
        )

    @staticmethod
    def add_transaction(
        statement,
        *,
        source_row,
        description,
        amount,
        direction,
        category,
        currency='NGN',
        confirmed=True,
        duplicate=False,
        transaction_date=None,
    ):
        return Transaction.objects.create(
            statement=statement,
            source_row=source_row,
            transaction_date=transaction_date or timezone.make_aware(
                datetime(2025, 3, 1),
            ),
            description=description,
            amount=Decimal(amount),
            direction=direction,
            category=category,
            currency=currency,
            is_confirmed=confirmed,
            is_duplicate=duplicate,
        )

    def test_guest_insights_group_currencies_and_exclude_ineligible_rows(self):
        statement = self.create_imported_statement()
        guest_hash = statement.guest_session_hash
        self.add_transaction(
            statement,
            source_row=102,
            description='Month boundary expense',
            amount='25',
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.TRANSPORT,
            transaction_date=timezone.make_aware(datetime(2025, 2, 1)),
        )
        self.add_transaction(
            statement,
            source_row=100,
            description='Not confirmed',
            amount='999',
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.FOOD,
            confirmed=False,
        )
        self.add_transaction(
            statement,
            source_row=101,
            description='Duplicate row',
            amount='800',
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.FOOD,
            duplicate=True,
        )

        preview = self.create_statement(
            guest_hash,
            status=StatementImport.Status.PREVIEW,
        )
        self.add_transaction(
            preview,
            source_row=1,
            description='Preview row',
            amount='5000',
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.FOOD,
        )
        expired = self.create_statement(
            guest_hash,
            status=StatementImport.Status.IMPORTED,
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.add_transaction(
            expired,
            source_row=1,
            description='Expired row',
            amount='6000',
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.FOOD,
        )
        other_guest = self.create_statement(
            'another-guest-session',
            status=StatementImport.Status.IMPORTED,
        )
        self.add_transaction(
            other_guest,
            source_row=1,
            description='Other guest row',
            amount='7000',
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.FOOD,
        )

        summaries = build_guest_insights(guest_hash)

        self.assertEqual([summary['currency'] for summary in summaries], ['NGN', 'USD'])
        naira = summaries[0]
        self.assertEqual(naira['money_in'], Decimal('1000'))
        self.assertEqual(naira['spending'], Decimal('725'))
        self.assertEqual(naira['net_flow'], Decimal('275'))
        self.assertEqual(naira['transfer_out'], Decimal('300'))
        self.assertEqual(naira['transaction_count'], 5)
        self.assertEqual(
            naira['period'],
            (date(2025, 1, 5), date(2025, 2, 10)),
        )
        self.assertEqual(
            [(row['name'], row['amount']) for row in naira['categories']],
            [('Food & groceries', Decimal('500')), ('Transport', Decimal('225'))],
        )
        months = {month['label']: month for month in naira['months']}
        self.assertEqual(months['Jan 2025']['money_in'], Decimal('1000'))
        self.assertEqual(months['Jan 2025']['spending'], Decimal('500'))
        self.assertEqual(months['Feb 2025']['spending'], Decimal('225'))

        dollars = summaries[1]
        self.assertEqual(dollars['money_in'], Decimal('50'))
        self.assertEqual(dollars['spending'], Decimal('20'))
        self.assertEqual(dollars['transaction_count'], 2)

        response = self.client.get(reverse('analytics:overview'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'NGN')
        self.assertContains(response, 'USD')
        self.assertNotContains(response, '7000.00')

        anonymous_browser = self.client_class()
        empty_response = anonymous_browser.get(reverse('analytics:overview'))
        self.assertContains(empty_response, 'Nothing to summarize yet')
        self.assertNotContains(empty_response, 'Salary payroll')

    def test_insights_page_shows_empty_state_without_confirmed_transactions(self):
        response = self.client.get(reverse('analytics:overview'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Nothing to summarize yet')
        self.assertContains(response, reverse('statements:upload'))
        self.assertEqual(build_guest_insights(None), [])
