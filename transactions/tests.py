from django.test import SimpleTestCase

from .categorization import suggest_category
from .models import Transaction


class CategorySuggestionTests(SimpleTestCase):
    def test_suggests_specific_categories_from_clear_descriptions(self):
        examples = (
            ('Shoprite groceries', Transaction.Direction.DEBIT, Transaction.Category.FOOD),
            ('Uber trip', Transaction.Direction.DEBIT, Transaction.Category.TRANSPORT),
            ('MTN data bundle', Transaction.Direction.DEBIT, Transaction.Category.AIRTIME_DATA),
            ('SportyBet deposit', Transaction.Direction.DEBIT, Transaction.Category.BETTING),
            ('Merchant refund', Transaction.Direction.CREDIT, Transaction.Category.REFUNDS),
            ('Savings contribution', Transaction.Direction.DEBIT, Transaction.Category.SAVINGS),
            ('House rent', Transaction.Direction.DEBIT, Transaction.Category.HOUSING),
            ('School fees', Transaction.Direction.DEBIT, Transaction.Category.EDUCATION),
            ('Bank transaction fee', Transaction.Direction.DEBIT, Transaction.Category.BANK_FEES),
            ('Salary payment', Transaction.Direction.CREDIT, Transaction.Category.INCOME),
        )

        for description, direction, expected in examples:
            with self.subTest(description=description):
                self.assertEqual(suggest_category(description, direction), expected)

    def test_does_not_guess_for_ambiguous_descriptions_or_debit_salary(self):
        self.assertEqual(
            suggest_category('Payment from Alex', Transaction.Direction.CREDIT),
            Transaction.Category.UNCATEGORIZED,
        )
        self.assertEqual(
            suggest_category('Salary payment', Transaction.Direction.DEBIT),
            Transaction.Category.UNCATEGORIZED,
        )
