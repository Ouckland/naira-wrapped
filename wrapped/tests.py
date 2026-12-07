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
        direction=Transaction.Direction.DEBIT,
        category=Transaction.Category.FOOD,
        currency='NGN',
        has_time=False,
        confirmed=True,
        duplicate=False,
    ):
        return Transaction.objects.create(
            statement=statement,
            source_row=source_row,
            transaction_date=transaction_date,
            description=description,
            amount=Decimal(amount),
            direction=direction,
            category=category,
            currency=currency,
            has_time=has_time,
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
            amount='7000',
            transaction_date=timezone.make_aware(
                datetime(2024, 12, 31, 23, 30),
            ),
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
        self.assertEqual(naira['recorded_credits'], Decimal('1050'))
        self.assertEqual(naira['recorded_debits'], Decimal('900'))
        self.assertEqual(naira['classified_spending'], Decimal('800'))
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
        self.assertEqual(
            naira['peak_spending_month']['label'],
            'January',
        )
        self.assertEqual(naira['peak_spending_month']['amount'], Decimal('500'))
        self.assertEqual(naira['largest_debit']['amount'], Decimal('500'))
        self.assertEqual(naira['largest_credit']['amount'], Decimal('1000'))
        self.assertEqual(naira['largest_debit']['date'], date(2025, 1, 5))
        self.assertEqual(len(naira['monthly_activity']), 3)
        self.assertEqual(
            naira['monthly_activity'][0]['recorded_credits'],
            Decimal('1000'),
        )
        self.assertEqual(
            naira['monthly_activity'][0]['recorded_debits'],
            Decimal('500'),
        )
        self.assertEqual(
            naira['monthly_activity'][2]['classified_spending'],
            Decimal('0.00'),
        )
        self.assertEqual(naira['busiest_day']['date'], date(2025, 1, 1))
        self.assertEqual(naira['busiest_day']['transaction_count'], 1)
        self.assertEqual(naira['most_active_month'], {
            'label': 'January',
            'transaction_count': 2,
        })
        self.assertEqual(naira['plot_twist']['previous_label'], 'January')
        self.assertEqual(naira['plot_twist']['current_label'], 'February')
        self.assertEqual(naira['plot_twist']['change_direction'], 'down')
        self.assertIsNone(naira['after_dark'])
        self.assertFalse(naira['personality'])
        self.assertEqual(
            [slide['kind'] for slide in naira['slides']],
            [
                'opening',
                'big-picture',
                'largest-debit',
                'largest-credit',
                'largest-transfer',
                'busiest-day',
                'spending-category',
                'expensive-month',
                'monthly-rhythm',
                'plot-twist',
                'finale',
            ],
        )
        self.assertEqual(naira['slide_count'], len(naira['slides']))

        dollars = stories[1]
        self.assertEqual(dollars['recorded_credits'], Decimal('0.00'))
        self.assertEqual(dollars['recorded_debits'], Decimal('25'))
        self.assertEqual(dollars['classified_spending'], Decimal('25'))
        self.assertEqual(dollars['currency'], 'USD')
        self.assertEqual(
            [slide['kind'] for slide in dollars['slides']],
            [
                'opening',
                'big-picture',
                'largest-debit',
                'busiest-day',
                'spending-category',
                'expensive-month',
                'monthly-rhythm',
                'finale',
            ],
        )

        latest_year_story = build_wrapped_stories(guest_hash, 2026)[0]
        self.assertIsNone(latest_year_story['top_category'])
        self.assertIsNone(latest_year_story['peak_spending_month'])
        self.assertIsNone(latest_year_story['largest_debit'])
        self.assertEqual(latest_year_story['slide_count'], 6)

        response = self.client.get(
            reverse('wrapped:overview'),
            {'year': 2025, 'currency': 'NGN'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertContains(response, 'Let’s talk about')
        self.assertContains(response, 'Recorded credits')
        self.assertContains(response, 'Recorded debits')
        self.assertContains(response, '1,050.00')
        self.assertContains(response, '900.00')
        self.assertContains(response, 'YOUR BUSIEST DAY')
        self.assertContains(response, 'YOUR FINANCIAL RHYTHM')
        self.assertEqual(
            response.content.count(b'data-slide-kind='),
            naira['slide_count'],
        )
        self.assertNotContains(response, '7,000.00')
        self.assertNotContains(response, 'Other guest row')

        anonymous_browser = self.client_class()
        empty_response = anonymous_browser.get(reverse('wrapped:overview'))
        self.assertContains(empty_response, 'Nothing to wrap yet')
        self.assertNotContains(empty_response, 'Salary payroll')

    def test_story_contains_all_eligible_moments_and_separates_transfer_rankings(self):
        statement = self.create_imported_statement()
        guest_hash = statement.guest_session_hash
        for month in range(1, 13):
            self.add_transaction(
                statement,
                source_row=100 + month,
                description=f'Merchant purchase {month}',
                amount=str(700 + month * 100),
                transaction_date=timezone.make_aware(
                    datetime(2025, month, 10, 23, 15),
                ),
                has_time=True,
            )
        self.add_transaction(
            statement,
            source_row=120,
            description='Salary payroll',
            amount='9000',
            direction=Transaction.Direction.CREDIT,
            category=Transaction.Category.INCOME,
            transaction_date=timezone.make_aware(datetime(2025, 8, 20, 12)),
        )
        for index in range(5):
            self.add_transaction(
                statement,
                source_row=130 + index,
                description='Transfer to Ada Example 080 123 4567',
                amount='100',
                category=Transaction.Category.TRANSFERS,
                has_time=True,
                transaction_date=timezone.make_aware(
                    datetime(2025, index + 1, 15, 14),
                ),
            )
        self.add_transaction(
            statement,
            source_row=140,
            description='Transfer to Bola Example account number 12345678',
            amount='600',
            category=Transaction.Category.TRANSFERS,
            has_time=True,
            transaction_date=timezone.make_aware(datetime(2025, 6, 15, 14)),
        )

        story = next(
            item for item in build_wrapped_stories(guest_hash, 2025)
            if item['currency'] == 'NGN'
        )

        self.assertEqual(
            [slide['kind'] for slide in story['slides']],
            [
                'opening',
                'big-picture',
                'largest-debit',
                'largest-credit',
                'largest-transfer',
                'recipients',
                'busiest-day',
                'spending-category',
                'expensive-month',
                'after-dark',
                'monthly-rhythm',
                'plot-twist',
                'personality',
                'finale',
            ],
        )
        self.assertEqual(story['slide_count'], 14)
        self.assertEqual(story['highest_total_destination']['name'], 'Bola Example')
        self.assertEqual(
            story['highest_total_destination']['amount'],
            Decimal('600'),
        )
        self.assertEqual(story['most_frequent_destination']['name'], 'Ada Example')
        self.assertEqual(
            story['most_frequent_destination']['transaction_count'],
            5,
        )
        self.assertEqual(story['largest_transfer']['recipient'], 'Bola Example')
        self.assertEqual(story['after_dark']['transaction_count'], 12)
        self.assertEqual(story['after_dark']['timestamped_count'], 18)
        self.assertEqual(story['after_dark']['share_percent'], 67)
        self.assertEqual(story['peak_spending_month']['activity_month_count'], 12)
        self.assertEqual(
            story['personality'][0]['label'],
            'The Midnight Mover',
        )

        response = self.client.get(
            reverse('wrapped:overview'),
            {'year': 2025, 'currency': 'NGN'},
        )
        self.assertContains(response, 'Bola Example')
        self.assertContains(response, 'Ada Example')
        self.assertContains(response, 'The Midnight Mover')
        self.assertNotContains(response, '080 123 4567')
        self.assertNotContains(response, '12345678')

    def test_refunds_savings_and_cash_are_not_classified_as_spending(self):
        statement = self.create_imported_statement()
        guest_hash = statement.guest_session_hash
        extra_rows = (
            (
                'Merchant refund',
                '800',
                Transaction.Category.REFUNDS,
            ),
            (
                'Savings contribution to account number 99887766',
                '900',
                Transaction.Category.SAVINGS,
            ),
            (
                'ATM withdrawal',
                '1000',
                Transaction.Category.CASH,
            ),
            (
                'SportyBet deposit',
                '3000',
                Transaction.Category.BETTING,
            ),
        )
        for index, (description, amount, category) in enumerate(extra_rows):
            self.add_transaction(
                statement,
                source_row=100 + index,
                description=description,
                amount=amount,
                category=category,
                transaction_date=timezone.make_aware(
                    datetime(2025, 4, index + 1),
                ),
            )

        story = next(
            item for item in build_wrapped_stories(guest_hash, 2025)
            if item['currency'] == 'NGN'
        )

        self.assertEqual(story['recorded_debits'], Decimal('6600'))
        self.assertEqual(story['classified_spending'], Decimal('3800'))
        self.assertEqual(story['top_category']['name'], 'Betting')
        self.assertEqual(story['top_category']['amount'], Decimal('3000'))
        self.assertNotIn('99887766', story['largest_debit']['description'])

    def test_transfer_story_ranks_clean_destination_labels_without_identifiers(self):
        statement = self.create_imported_statement()
        transfers = (
            (100, 'Transfer to Ada Example 080 123 4567', '100'),
            (101, 'Transfer to Ada Example 080 123 4567', '50'),
            (102, 'Sent to Bola Example account number 12345678', '300'),
        )
        for source_row, description, amount in transfers:
            self.add_transaction(
                statement,
                source_row=source_row,
                description=description,
                amount=amount,
                category=Transaction.Category.TRANSFERS,
                transaction_date=timezone.make_aware(
                    datetime(2025, 3, source_row - 89),
                ),
            )

        story = next(
            item for item in build_wrapped_stories(
                statement.guest_session_hash,
                2025,
            )
            if item['currency'] == 'NGN'
        )

        self.assertEqual(story['highest_total_destination']['name'], 'Bola Example')
        self.assertEqual(
            story['highest_total_destination']['amount'],
            Decimal('300'),
        )
        self.assertEqual(
            story['most_frequent_destination']['name'],
            'Ada Example',
        )
        self.assertEqual(
            story['most_frequent_destination']['transaction_count'],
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
