from django.db import models
from django.utils import timezone

from statements.models import StatementImport


class Transaction(models.Model):
    class Direction(models.TextChoices):
        CREDIT = 'credit', 'Credit'
        DEBIT = 'debit', 'Debit'

    class Category(models.TextChoices):
        UNCATEGORIZED = 'uncategorized', 'Uncategorized'
        INCOME = 'income', 'Income'
        TRANSFERS = 'transfers', 'Transfers'
        BETTING = 'betting', 'Betting'
        REFUNDS = 'refunds', 'Refunds & reversals'
        SAVINGS = 'savings', 'Savings movements'
        FOOD = 'food', 'Food & groceries'
        TRANSPORT = 'transport', 'Transport'
        BILLS = 'bills', 'Bills & utilities'
        AIRTIME_DATA = 'airtime_data', 'Airtime & data'
        HOUSING = 'housing', 'Housing'
        EDUCATION = 'education', 'Education'
        SHOPPING = 'shopping', 'Shopping'
        HEALTH = 'health', 'Health'
        ENTERTAINMENT = 'entertainment', 'Entertainment'
        BANK_FEES = 'bank_fees', 'Bank fees'
        CASH = 'cash', 'Cash'

    class CategorySource(models.TextChoices):
        UNASSIGNED = 'unassigned', 'Unassigned'
        RULE = 'rule', 'Rule suggestion'
        MANUAL = 'manual', 'Manually assigned'

    statement = models.ForeignKey(
        StatementImport,
        on_delete=models.CASCADE,
        related_name='transactions',
    )
    source_row = models.PositiveIntegerField()
    transaction_date = models.DateTimeField()
    has_time = models.BooleanField(default=False)
    description = models.CharField(max_length=500)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    direction = models.CharField(max_length=6, choices=Direction.choices)
    currency = models.CharField(max_length=3, default='NGN')
    external_reference = models.CharField(max_length=255, blank=True)
    display_description = models.CharField(max_length=500, blank=True)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.UNCATEGORIZED,
    )
    category_source = models.CharField(
        max_length=12,
        choices=CategorySource.choices,
        default=CategorySource.UNASSIGNED,
    )
    balance_after = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        null=True,
        blank=True,
    )
    is_duplicate = models.BooleanField(default=False)
    is_confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ('transaction_date', 'source_row')
        constraints = [
            models.UniqueConstraint(
                fields=('statement', 'source_row'),
                name='txn_statement_source_row_uniq',
            ),
        ]
        indexes = [
            models.Index(
                fields=('transaction_date', 'direction'),
                name='txn_date_direction_idx',
            ),
            models.Index(
                fields=('external_reference',),
                name='txn_external_ref_idx',
            ),
        ]

    def __str__(self):
        return f'{self.transaction_date:%Y-%m-%d} {self.direction} {self.currency} {self.amount}'
