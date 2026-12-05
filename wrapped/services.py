from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import ExtractYear, TruncDate, TruncMonth
from django.utils import timezone

from statements.models import StatementImport
from transactions.models import Transaction

ZERO = Decimal('0.00')


def _bar_height(amount, maximum):
    if amount <= ZERO or maximum <= ZERO:
        return 0
    percentage = (amount * 100 / maximum).quantize(Decimal('1'))
    return max(2, min(100, int(percentage)))


def _eligible_transactions(guest_session_hash):
    if not guest_session_hash:
        return Transaction.objects.none()

    return Transaction.objects.filter(
        statement__guest_session_hash=guest_session_hash,
        statement__status=StatementImport.Status.IMPORTED,
        statement__expires_at__gt=timezone.now(),
        is_confirmed=True,
        is_duplicate=False,
    ).order_by()


def get_wrapped_years(guest_session_hash):
    transactions = _eligible_transactions(guest_session_hash)
    if not guest_session_hash:
        return []

    local_year = ExtractYear(
        'transaction_date',
        tzinfo=timezone.get_current_timezone(),
    )
    return list(
        transactions.annotate(year=local_year)
        .values_list('year', flat=True)
        .distinct()
        .order_by('-year')
    )


def get_wrapped_currencies(guest_session_hash, year):
    if not guest_session_hash:
        return []

    transactions = _eligible_transactions(guest_session_hash)
    local_year = ExtractYear(
        'transaction_date',
        tzinfo=timezone.get_current_timezone(),
    )
    return list(
        transactions.annotate(year=local_year)
        .filter(year=year)
        .values_list('currency', flat=True)
        .distinct()
        .order_by('currency')
    )


def _currency_story(transactions, year, currency):
    currency_transactions = transactions.filter(currency=currency)
    local_timezone = timezone.get_current_timezone()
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
        first_transaction=Min('transaction_date'),
        last_transaction=Max('transaction_date'),
        active_days=Count(
            TruncDate('transaction_date', tzinfo=local_timezone),
            distinct=True,
        ),
        active_months=Count(
            TruncMonth('transaction_date', tzinfo=local_timezone),
            distinct=True,
        ),
    )

    category_rows = list(
        currency_transactions.filter(
            direction=Transaction.Direction.DEBIT,
        ).exclude(
            category__in=(
                Transaction.Category.TRANSFERS,
                Transaction.Category.UNCATEGORIZED,
            ),
        ).values(
            'category',
        ).annotate(
            amount=Sum('amount'),
            transaction_count=Count('pk'),
        ).order_by('-amount', 'category')
    )
    categorized_spending = sum(
        (row['amount'] for row in category_rows),
        ZERO,
    )
    top_category = None
    if category_rows and categorized_spending:
        top_row = category_rows[0]
        share = (top_row['amount'] * 100 / categorized_spending).quantize(
            Decimal('1'),
            rounding=ROUND_HALF_UP,
        )
        top_category = {
            'name': dict(Transaction.Category.choices)[top_row['category']],
            'amount': top_row['amount'],
            'amount_display': f"{top_row['amount']:,.2f}",
            'transaction_count': top_row['transaction_count'],
            'share_percent': int(share),
        }

    monthly_rows = list(currency_transactions.exclude(
        category=Transaction.Category.TRANSFERS,
    ).annotate(
        month=TruncMonth('transaction_date', tzinfo=local_timezone),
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
    ).order_by('month'))
    months_by_number = {row['month'].month: row for row in monthly_rows}
    peak_month = None
    if any(row['spending'] > ZERO for row in months_by_number.values()):
        peak_month_number = max(
            months_by_number,
            key=lambda month_number: (
                months_by_number[month_number]['spending'],
                -month_number,
            ),
        )
        peak_amount = months_by_number[peak_month_number]['spending']
        peak_month = {
            'number': peak_month_number,
            'label': date(year, peak_month_number, 1).strftime('%B'),
            'amount': peak_amount,
            'amount_display': f'{peak_amount:,.2f}',
        }

    monthly_maximum = max(
        (
            max(row['money_in'], row['spending'])
            for row in monthly_rows
        ),
        default=ZERO,
    )
    monthly_trend = []
    if monthly_rows:
        for month_number in range(1, 13):
            row = months_by_number.get(month_number, {})
            money_in = row.get('money_in', ZERO)
            spending = row.get('spending', ZERO)
            monthly_trend.append({
                'label': date(year, month_number, 1).strftime('%b'),
                'money_in': money_in,
                'money_in_display': f'{money_in:,.2f}',
                'money_in_height': _bar_height(money_in, monthly_maximum),
                'spending': spending,
                'spending_display': f'{spending:,.2f}',
                'spending_height': _bar_height(spending, monthly_maximum),
            })

    largest_transaction = (
        currency_transactions.filter(
            direction=Transaction.Direction.DEBIT,
            amount__gt=ZERO,
        ).exclude(
            category=Transaction.Category.TRANSFERS,
        ).order_by(
            '-amount',
            'transaction_date',
            'pk',
        ).first()
    )
    largest_outflow = None
    if largest_transaction:
        largest_outflow = {
            'amount': largest_transaction.amount,
            'amount_display': f'{largest_transaction.amount:,.2f}',
            'date': timezone.localtime(
                largest_transaction.transaction_date,
            ).date(),
        }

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

    has_transfers = bool(totals['transfer_in'] or totals['transfer_out'])
    slide_count = (
        4
        + bool(totals['money_in'])
        + bool(totals['spending'])
        + bool(monthly_trend)
        + bool(top_category)
        + bool(largest_outflow)
        + has_transfers
    )
    return {
        'year': year,
        'currency': currency,
        'money_in': totals['money_in'],
        'money_in_display': f"{totals['money_in']:,.2f}",
        'spending': totals['spending'],
        'spending_display': f"{totals['spending']:,.2f}",
        'net_flow': totals['money_in'] - totals['spending'],
        'net_flow_display': f"{totals['money_in'] - totals['spending']:,.2f}",
        'transfer_in': totals['transfer_in'],
        'transfer_in_display': f"{totals['transfer_in']:,.2f}",
        'transfer_out': totals['transfer_out'],
        'transfer_out_display': f"{totals['transfer_out']:,.2f}",
        'transaction_count': totals['transaction_count'],
        'active_days': totals['active_days'],
        'active_months': totals['active_months'],
        'period': period,
        'monthly_trend': monthly_trend,
        'top_category': top_category,
        'peak_month': peak_month,
        'largest_outflow': largest_outflow,
        'slide_count': slide_count,
    }


def build_wrapped_stories(guest_session_hash, year):
    if not guest_session_hash:
        return []

    transactions = _eligible_transactions(guest_session_hash)
    local_year = ExtractYear(
        'transaction_date',
        tzinfo=timezone.get_current_timezone(),
    )
    year_transactions = transactions.annotate(year=local_year).filter(year=year)
    currencies = year_transactions.values_list(
        'currency',
        flat=True,
    ).distinct().order_by('currency')
    return [
        _currency_story(year_transactions, year, currency)
        for currency in currencies
    ]
