from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re

from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import (
    ExtractWeekDay,
    ExtractYear,
    TruncDate,
    TruncMonth,
)
from django.utils import timezone

from statements.models import StatementImport
from transactions.models import Transaction

ZERO = Decimal('0.00')
WEEKDAYS = (
    (2, 'Monday', 'Mon'),
    (3, 'Tuesday', 'Tue'),
    (4, 'Wednesday', 'Wed'),
    (5, 'Thursday', 'Thu'),
    (6, 'Friday', 'Fri'),
    (7, 'Saturday', 'Sat'),
    (1, 'Sunday', 'Sun'),
)
RECIPIENT_PATTERNS = (
    re.compile(r'\b(?:beneficiary|recipient)\s*[:=]\s*(.+)$', re.IGNORECASE),
    re.compile(
        r'\b(?:transfer|fund\s+transfer|bank\s+transfer|sent|paid|payment)'
        r'\s+to\s*[:=-]?\s*(.+)$',
        re.IGNORECASE,
    ),
)
RECIPIENT_METADATA = re.compile(
    r'\b(?:account(?:\s*(?:number|no|#))?|acct|phone|mobile|'
    r'ref(?:erence)?|transaction\s*id)\b.*$',
    re.IGNORECASE,
)
RECIPIENT_DIGITS = re.compile(r'(?<!\w)\+?\d[\d ().-]{5,}\d(?!\w)')
GENERIC_RECIPIENTS = {
    'account',
    'bank',
    'bank account',
    'other bank',
    'own account',
    'self',
    'transfer',
    'unknown',
    'wallet',
}


def _recipient_label(description):
    for pattern in RECIPIENT_PATTERNS:
        match = pattern.search(description)
        if not match:
            continue

        candidate = RECIPIENT_METADATA.sub('', match.group(1))
        candidate = RECIPIENT_DIGITS.sub(' ', candidate)
        candidate = re.split(r'[|;]', candidate, maxsplit=1)[0]
        words = [
            word.strip('_-')
            for word in candidate.split()
            if not any(character.isdigit() for character in word)
        ]
        label = ' '.join(word for word in words if word)
        label = re.sub(r'[^\w\s’\'-]', ' ', label, flags=re.UNICODE)
        label = re.sub(r'\s+', ' ', label).strip(' -_.,:')
        if (
            2 <= len(label) <= 80
            and any(character.isalpha() for character in label)
            and label.casefold() not in GENERIC_RECIPIENTS
        ):
            return label
    return None


def _transfer_destination_stories(currency_transactions):
    destinations = {}
    rows = currency_transactions.filter(
        direction=Transaction.Direction.DEBIT,
        category=Transaction.Category.TRANSFERS,
        amount__gt=ZERO,
    ).values('description').annotate(
        amount=Sum('amount'),
        transaction_count=Count('pk'),
    ).order_by()
    for row in rows:
        name = _recipient_label(row['description'])
        if not name:
            continue

        key = name.casefold()
        destination = destinations.setdefault(key, {
            'name': name,
            'amount': ZERO,
            'transaction_count': 0,
        })
        destination['amount'] += row['amount']
        destination['transaction_count'] += row['transaction_count']

    ranked_destinations = list(destinations.values())
    if not ranked_destinations:
        return None, None

    by_total = sorted(
        ranked_destinations,
        key=lambda item: (
            -item['amount'],
            -item['transaction_count'],
            item['name'].casefold(),
        ),
    )
    by_frequency = sorted(
        ranked_destinations,
        key=lambda item: (
            -item['transaction_count'],
            -item['amount'],
            item['name'].casefold(),
        ),
    )
    highest_total = dict(by_total[0])
    most_frequent = dict(by_frequency[0])
    for destination in (highest_total, most_frequent):
        destination['amount_display'] = f"{destination['amount']:,.2f}"
    return highest_total, most_frequent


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

    weekday_rows = {
        row['weekday']: row['transaction_count']
        for row in currency_transactions.annotate(
            weekday=ExtractWeekDay(
                'transaction_date',
                tzinfo=local_timezone,
            ),
        ).values(
            'weekday',
        ).annotate(
            transaction_count=Count('pk'),
        )
    }
    weekday_maximum = max(weekday_rows.values(), default=0)
    weekday_activity = [
        {
            'label': label,
            'short_label': short_label,
            'transaction_count': weekday_rows.get(weekday, 0),
            'height': _bar_height(
                Decimal(weekday_rows.get(weekday, 0)),
                Decimal(weekday_maximum),
            ),
        }
        for weekday, label, short_label in WEEKDAYS
    ]
    most_active_day = max(
        weekday_activity,
        key=lambda item: item['transaction_count'],
    )
    most_active_day = {
        'label': most_active_day['label'],
        'transaction_count': most_active_day['transaction_count'],
    }

    active_month_row = currency_transactions.annotate(
        month=TruncMonth('transaction_date', tzinfo=local_timezone),
    ).values(
        'month',
    ).annotate(
        transaction_count=Count('pk'),
    ).order_by(
        '-transaction_count',
        'month',
    ).first()
    most_active_month = None
    if active_month_row:
        month = active_month_row['month']
        most_active_month = {
            'label': month.strftime('%B'),
            'transaction_count': active_month_row['transaction_count'],
        }

    top_transfer_destination, most_frequent_transfer_destination = (
        _transfer_destination_stories(currency_transactions)
    )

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

    slide_count = (
        3
        + bool(monthly_trend)
        + bool(top_category)
        + bool(largest_outflow)
        + bool(top_transfer_destination)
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
        'weekday_activity': weekday_activity,
        'most_active_day': most_active_day,
        'most_active_month': most_active_month,
        'top_transfer_destination': top_transfer_destination,
        'most_frequent_transfer_destination': most_frequent_transfer_destination,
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
