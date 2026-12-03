from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from statements.models import StatementImport
from transactions.models import Transaction

ZERO = Decimal('0.00')
TREND_MONTHS = 12


def _shift_month(month, offset):
    month_number = month.year * 12 + month.month - 1 + offset
    year, month_index = divmod(month_number, 12)
    return date(year, month_index + 1, 1)


def _bar_height(amount, maximum):
    if not maximum:
        return 0
    percentage = (amount * 100 / maximum).quantize(
        Decimal('1'),
        rounding=ROUND_HALF_UP,
    )
    return max(2, min(100, int(percentage)))


def _monthly_trend(transactions):
    monthly_rows = transactions.exclude(
        category=Transaction.Category.TRANSFERS,
    ).annotate(
        month=TruncMonth('transaction_date'),
    ).values(
        'month',
    ).annotate(
        money_in=Sum(
            'amount',
            filter=Q(direction=Transaction.Direction.CREDIT),
            default=ZERO,
        ),
        spending=Sum(
            'amount',
            filter=Q(direction=Transaction.Direction.DEBIT),
            default=ZERO,
        ),
    ).order_by('month')

    totals_by_month = {}
    for row in monthly_rows:
        month = row['month'].date().replace(day=1)
        totals_by_month[(month.year, month.month)] = row

    if not totals_by_month:
        return []

    last_year, last_month = max(totals_by_month)
    last_date = date(last_year, last_month, 1)
    first_date = _shift_month(last_date, -(TREND_MONTHS - 1))
    months = []
    maximum = max(
        max(row['money_in'], row['spending'])
        for row in totals_by_month.values()
    )

    for offset in range(TREND_MONTHS):
        month = _shift_month(first_date, offset)
        totals = totals_by_month.get(
            (month.year, month.month),
            {'money_in': ZERO, 'spending': ZERO},
        )
        months.append({
            'label': month.strftime('%b %Y'),
            'money_in': totals['money_in'],
            'spending': totals['spending'],
            'money_in_height': _bar_height(totals['money_in'], maximum),
            'spending_height': _bar_height(totals['spending'], maximum),
        })
    return months


def _currency_summary(transactions, currency):
    currency_transactions = transactions.filter(currency=currency)
    totals = currency_transactions.aggregate(
        money_in=Sum(
            'amount',
            filter=(
                Q(direction=Transaction.Direction.CREDIT)
                & ~Q(category=Transaction.Category.TRANSFERS)
            ),
            default=ZERO,
        ),
        spending=Sum(
            'amount',
            filter=(
                Q(direction=Transaction.Direction.DEBIT)
                & ~Q(category=Transaction.Category.TRANSFERS)
            ),
            default=ZERO,
        ),
        transfer_in=Sum(
            'amount',
            filter=(
                Q(direction=Transaction.Direction.CREDIT)
                & Q(category=Transaction.Category.TRANSFERS)
            ),
            default=ZERO,
        ),
        transfer_out=Sum(
            'amount',
            filter=(
                Q(direction=Transaction.Direction.DEBIT)
                & Q(category=Transaction.Category.TRANSFERS)
            ),
            default=ZERO,
        ),
        transaction_count=Count('pk'),
        uncategorized_count=Count(
            'pk',
            filter=Q(category=Transaction.Category.UNCATEGORIZED),
        ),
        first_transaction=Min('transaction_date'),
        last_transaction=Max('transaction_date'),
    )
    spending = totals['spending']
    categories = currency_transactions.filter(
        direction=Transaction.Direction.DEBIT,
    ).exclude(
        category=Transaction.Category.TRANSFERS,
    ).values(
        'category',
    ).annotate(
        amount=Sum('amount'),
        transaction_count=Count('pk'),
    ).order_by('-amount')

    category_labels = dict(Transaction.Category.choices)
    category_rows = [
        {
            'name': category_labels[row['category']],
            'amount': row['amount'],
            'transaction_count': row['transaction_count'],
            'share_percent': _bar_height(row['amount'], spending),
        }
        for row in categories
    ]

    first_transaction = totals['first_transaction']
    last_transaction = totals['last_transaction']
    period = (
        (
            timezone.localtime(first_transaction).date(),
            timezone.localtime(last_transaction).date(),
        )
        if first_transaction and last_transaction
        else None
    )
    return {
        'currency': currency,
        'money_in': totals['money_in'],
        'spending': spending,
        'net_flow': totals['money_in'] - spending,
        'transfer_in': totals['transfer_in'],
        'transfer_out': totals['transfer_out'],
        'transaction_count': totals['transaction_count'],
        'uncategorized_count': totals['uncategorized_count'],
        'period': period,
        'months': _monthly_trend(currency_transactions),
        'categories': category_rows,
    }


def build_guest_insights(guest_session_hash):
    if not guest_session_hash:
        return []

    transactions = Transaction.objects.filter(
        statement__guest_session_hash=guest_session_hash,
        statement__status=StatementImport.Status.IMPORTED,
        statement__expires_at__gt=timezone.now(),
        is_confirmed=True,
        is_duplicate=False,
    ).order_by()
    currencies = transactions.values_list('currency', flat=True).distinct().order_by(
        'currency',
    )
    return [
        _currency_summary(transactions, currency)
        for currency in currencies
    ]
