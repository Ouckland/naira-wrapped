from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from statements.models import StatementImport
from statements.services import confirm_statement, process_statement
from transactions.models import Transaction

from .services import (
    build_wrapped_stories,
    get_wrapped_currencies,
    get_wrapped_years,
)


class WrappedStoryTests(TestCase):
    def tearDown(self):
        for statement in StatementImport.objects.all():
            statement.uploaded_file.delete(save=False)
        super().tearDown()

    def create_imported_statement(self):
        response = self.client.post(reverse('statements:upload'), {
            'institution': StatementImport.Institution.OPAY,
            'statement_file': SimpleUploadedFile(
                'wrapped.csv',
                (
                    b'date,description,amount,direction,currency,reference\n'
                    b'2025-01-01,Salary payroll,1000,credit,NGN,SALARY-1\n'
                    b'2025-01-05,Shoprite groceries,500,debit,NGN,FOOD-1\n'
                    b'2025-02-01,Uber trip,300,debit,NGN,RIDE-1\n'
                    b'2025-03-01,Transfer to wallet,100,debit,NGN,TRANSFER-OUT\n'
                    b'2025-03-02,Transfer from wallet,50,credit,NGN,TRANSFER-IN\n'
                    b'2025-01-03,Shoprite groceries,25,debit,USD,USD-FOOD\n'
                    b'2026-04-04,Salary payroll,10,credit,NGN,SALARY-2026\n'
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
        transaction_date,
        amount='9000',
        confirmed=True,
        duplicate=False,
    ):
        return Transaction.objects.create(
            statement=statement,
            source_row=source_row,
            transaction_date=transaction_date,
            description=description,
            amount=Decimal(amount),
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.FOOD,
            currency='NGN',
            is_confirmed=confirmed,
            is_duplicate=duplicate,
        )

    def test_story_is_year_scoped_currency_separated_and_guest_private(self):
        statement = self.create_imported_statement()
        guest_hash = statement.guest_session_hash
        self.add_transaction(
            statement,
            source_row=100,
            description='Not confirmed',
            transaction_date=timezone.make_aware(datetime(2025, 6, 1)),
            confirmed=False,
        )
        self.add_transaction(
            statement,
            source_row=101,
            description='Duplicate row',
            transaction_date=timezone.make_aware(datetime(2025, 6, 2)),
            duplicate=True,
        )
        self.add_transaction(
            statement,
            source_row=102,
            description='Previous local year',
            transaction_date=timezone.make_aware(datetime(2024, 12, 31, 23, 30)),
            amount='7000',
        )
        preview = self.create_statement(
            guest_hash,
            status=StatementImport.Status.PREVIEW,
        )
        self.add_transaction(
            preview,
            source_row=1,
            description='Preview row',
            transaction_date=timezone.make_aware(datetime(2025, 7, 1)),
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
            transaction_date=timezone.make_aware(datetime(2025, 8, 1)),
        )
        other_guest = self.create_statement(
            'another-guest-session',
            status=StatementImport.Status.IMPORTED,
        )
        self.add_transaction(
            other_guest,
            source_row=1,
            description='Other guest row',
            transaction_date=timezone.make_aware(datetime(2025, 9, 1)),
        )

        self.assertEqual(get_wrapped_years(guest_hash), [2026, 2025, 2024])
        self.assertEqual(
            get_wrapped_currencies(guest_hash, 2025),
            ['NGN', 'USD'],
        )
        stories = build_wrapped_stories(guest_hash, 2025)
        self.assertEqual([story['currency'] for story in stories], ['NGN', 'USD'])

        naira = stories[0]
        self.assertEqual(naira['money_in'], Decimal('1000'))
        self.assertEqual(naira['spending'], Decimal('800'))
        self.assertEqual(naira['net_flow'], Decimal('200'))
        self.assertEqual(naira['transfer_in'], Decimal('50'))
        self.assertEqual(naira['transfer_out'], Decimal('100'))
        self.assertEqual(naira['transaction_count'], 5)
        self.assertEqual(naira['active_days'], 5)
        self.assertEqual(naira['active_months'], 3)
        self.assertEqual(
            naira['period'],
            (date(2025, 1, 1), date(2025, 3, 2)),
        )
        self.assertEqual(naira['top_category']['name'], 'Food & groceries')
        self.assertEqual(naira['top_category']['amount'], Decimal('500'))
        self.assertEqual(naira['top_category']['share_percent'], 63)
        self.assertEqual(naira['peak_month']['label'], 'January')
        self.assertEqual(naira['peak_month']['amount'], Decimal('500'))
        self.assertEqual(naira['largest_outflow']['amount'], Decimal('500'))
        self.assertEqual(naira['largest_outflow']['date'], date(2025, 1, 5))
        self.assertEqual(len(naira['monthly_trend']), 12)
        self.assertEqual(naira['monthly_trend'][0]['money_in'], Decimal('1000'))
        self.assertEqual(naira['monthly_trend'][0]['spending'], Decimal('500'))
        self.assertEqual(naira['monthly_trend'][0]['money_in_height'], 100)
        self.assertEqual(naira['monthly_trend'][0]['spending_height'], 50)
        self.assertEqual(naira['monthly_trend'][1]['spending'], Decimal('300'))
        self.assertEqual(naira['monthly_trend'][1]['spending_height'], 30)
        self.assertEqual(naira['monthly_trend'][2]['spending_height'], 0)
        self.assertEqual(naira['slide_count'], 6)
        self.assertEqual(naira['most_active_day'], {
            'label': 'Saturday',
            'transaction_count': 2,
        })
        self.assertEqual(naira['most_active_month'], {
            'label': 'January',
            'transaction_count': 2,
        })
        self.assertEqual(len(naira['weekday_activity']), 7)

        dollars = stories[1]
        self.assertEqual(dollars['money_in'], Decimal('0.00'))
        self.assertEqual(dollars['spending'], Decimal('25'))
        self.assertEqual(dollars['currency'], 'USD')
        self.assertEqual(dollars['slide_count'], 6)

        latest_year_story = build_wrapped_stories(guest_hash, 2026)[0]
        self.assertIsNone(latest_year_story['top_category'])
        self.assertIsNone(latest_year_story['peak_month'])
        self.assertIsNone(latest_year_story['largest_outflow'])
        self.assertEqual(latest_year_story['slide_count'], 4)

        latest_response = self.client.get(reverse('wrapped:overview'))
        self.assertContains(latest_response, 'Your 2026 Wrapped')

        response = self.client.get(
            reverse('wrapped:overview'),
            {'year': 2025, 'currency': 'NGN'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertContains(response, 'Food &amp; groceries')
        self.assertContains(response, 'January')
        self.assertContains(response, 'YOUR MOST ACTIVE DAY')
        self.assertContains(response, 'data-wrapped-progress')
        self.assertContains(response, 'Swipe sideways')
        self.assertContains(response, 'From the statements you shared')
        self.assertNotContains(response, '7,000.00')
        self.assertEqual(
            response.content.count(b'data-wrapped-slide aria-labelledby='),
            naira['slide_count'],
        )
        self.assertContains(response, 'data-wrapped-audio preload="none"')
        self.assertContains(response, 'data-audio-play disabled')
        self.assertContains(response, 'Your story works without audio.')

        anonymous_browser = self.client_class()
        empty_response = anonymous_browser.get(reverse('wrapped:overview'))
        self.assertContains(empty_response, 'Nothing to wrap yet')
        self.assertNotContains(empty_response, 'Salary payroll')

    def test_transfer_story_ranks_clean_destination_labels_without_identifiers(self):
        statement = self.create_imported_statement()
        transfers = (
            (100, 'Transfer to Ada Example 080 123 4567', '100'),
            (101, 'Transfer to Ada Example 080 123 4567', '50'),
            (102, 'Sent to Bola Example account number 12345678', '300'),
        )
        for source_row, description, amount in transfers:
            Transaction.objects.create(
                statement=statement,
                source_row=source_row,
                transaction_date=timezone.make_aware(
                    datetime(2025, 3, source_row - 89),
                ),
                description=description,
                amount=Decimal(amount),
                direction=Transaction.Direction.DEBIT,
                category=Transaction.Category.TRANSFERS,
                currency='NGN',
                is_confirmed=True,
            )

        story = next(
            item for item in build_wrapped_stories(
                statement.guest_session_hash,
                2025,
            )
            if item['currency'] == 'NGN'
        )
        self.assertEqual(story['top_transfer_destination']['name'], 'Bola Example')
        self.assertEqual(
            story['top_transfer_destination']['amount'],
            Decimal('300'),
        )
        self.assertEqual(
            story['most_frequent_transfer_destination']['name'],
            'Ada Example',
        )
        self.assertEqual(
            story['most_frequent_transfer_destination']['transaction_count'],
            2,
        )

        response = self.client.get(
            reverse('wrapped:overview'),
            {'year': 2025, 'currency': 'NGN'},
        )
        self.assertContains(response, 'Bola Example')
        self.assertContains(response, 'Ada Example')
        self.assertNotContains(response, '080 123 4567')
        self.assertNotContains(response, '12345678')

    def test_betting_can_become_the_largest_spending_category(self):
        statement = self.create_imported_statement()
        Transaction.objects.create(
            statement=statement,
            source_row=100,
            transaction_date=timezone.make_aware(datetime(2025, 6, 1)),
            description='SportyBet deposit',
            amount=Decimal('3000'),
            direction=Transaction.Direction.DEBIT,
            category=Transaction.Category.BETTING,
            currency='NGN',
            is_confirmed=True,
        )

        story = next(
            item for item in build_wrapped_stories(
                statement.guest_session_hash,
                2025,
            )
            if item['currency'] == 'NGN'
        )
        self.assertEqual(story['top_category']['name'], 'Betting')
        self.assertEqual(story['top_category']['amount'], Decimal('3000'))

    def test_invalid_year_and_currency_are_reported(self):
        self.create_imported_statement()

        invalid_year = self.client.get(
            reverse('wrapped:overview'),
            {'year': '1900'},
        )
        self.assertContains(
            invalid_year,
            'Choose a year from your available statement data.',
        )
        self.assertNotContains(invalid_year, 'Your 2026')

        invalid_currency = self.client.get(
            reverse('wrapped:overview'),
            {'year': '2025', 'currency': 'EUR'},
        )
        self.assertContains(
            invalid_currency,
            'Choose a currency available for that year.',
        )
        self.assertNotContains(invalid_currency, 'Your 2025')
