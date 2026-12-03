from django.db import models
from django.utils import timezone

from statements.models import StatementImport


class Transaction(models.Model):
    class Direction(models.TextChoices):
        CREDIT = 'credit', 'Credit'
        DEBIT = 'debit', 'Debit'

    statement = models.ForeignKey(
        StatementImport,
        on_delete=models.CASCADE,
        related_name='transactions',
    )
    source_row = models.PositiveIntegerField()
    transaction_date = models.DateTimeField()
    description = models.CharField(max_length=500)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    direction = models.CharField(max_length=6, choices=Direction.choices)
    currency = models.CharField(max_length=3, default='NGN')
    external_reference = models.CharField(max_length=255, blank=True)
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
