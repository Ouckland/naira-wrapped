from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re

from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import (
    ExtractHour,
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
    r'ref(?:erence)?|transaction\s*id|customer\s*id)\b.*$',
    re.IGNORECASE,
)
RECIPIENT_DIGITS = re.compile(r'(?<!\w)\+?\d[\d ().-]{5,}\d(?!\w)')
SENSITIVE_DIGITS = re.compile(r'(?<!\w)\+?\d[\d ()./-]{5,}\d(?!\w)')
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
NON_SPENDING_CATEGORIES = (
    Transaction.Category.TRANSFERS,
    Transaction.Category.UNCATEGORIZED,
    Transaction.Category.INCOME,
    Transaction.Category.REFUNDS,
    Transaction.Category.SAVINGS,
    Transaction.Category.CASH,
)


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


def _safe_description(description):
    cleaned = RECIPIENT_METADATA.sub('', description)
    cleaned = SENSITIVE_DIGITS.sub(' ', cleaned)
    cleaned = re.split(r'[|;]', cleaned, maxsplit=1)[0]
    cleaned = re.sub(r'[^\w\s’\'-]', ' ', cleaned, flags=re.UNICODE)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' -_.,:')
    return cleaned[:80] or None


def _refund_description_filter():
    return (
        Q(description__icontains='refund')
        | Q(description__icontains='reversal')
        | Q(description__icontains='reversed')
        | Q(description__icontains='chargeback')
    )


def _classified_spending(transactions):
    return transactions.filter(
        direction=Transaction.Direction.DEBIT,
    ).exclude(
        category__in=NON_SPENDING_CATEGORIES,
    ).exclude(
        _refund_description_filter(),
    )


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
        return None, None, []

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
    for destination in ranked_destinations:
        destination['amount_display'] = f"{destination['amount']:,.2f}"
    return by_total[0], by_frequency[0], by_frequency[:3]


def _bar_height(amount, maximum):
    if amount <= ZERO or maximum <= ZERO:
        return 0
    percentage = (amount * 100 / maximum).quantize(Decimal('1'))
    return max(2, min(100, int(percentage)))


def _percentage(part, total):
    if not total:
        return 0
    return int(
        (Decimal(part) * 100 / Decimal(total)).quantize(
            Decimal('1'),
            rounding=ROUND_HALF_UP,
        )
    )


def _transaction_moment(transaction):
    local_date = timezone.localtime(transaction.transaction_date)
    description = _safe_description(
        transaction.display_description or transaction.description,
    )
    return {
        'amount': transaction.amount,
        'amount_display': f'{transaction.amount:,.2f}',
        'date': local_date.date(),
        'description': description or 'A recorded transaction',
        'currency': transaction.currency,
    }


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


def _currency_story(transactions, year, currency, currency_count):
    currency_transactions = transactions.filter(currency=currency)
    local_timezone = timezone.get_current_timezone()
    totals = currency_transactions.aggregate(
        recorded_credits=Sum(
            'amount',
            filter=Q(direction=Transaction.Direction.CREDIT),
            default=ZERO,
        ),
        recorded_debits=Sum(
            'amount',
            filter=Q(direction=Transaction.Direction.DEBIT),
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
        transfer_out_count=Count(
            'pk',
            filter=(
                Q(direction=Transaction.Direction.DEBIT)
                & Q(category=Transaction.Category.TRANSFERS)
            ),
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
        _classified_spending(currency_transactions)
        .values('category')
        .annotate(
            amount=Sum('amount'),
            transaction_count=Count('pk'),
        )
        .order_by('-amount', 'category')
    )
    classified_spending = sum(
        (row['amount'] for row in category_rows),
        ZERO,
    )
    top_category = None
    if category_rows and classified_spending:
        top_row = category_rows[0]
        top_category = {
            'name': dict(Transaction.Category.choices)[top_row['category']],
            'amount': top_row['amount'],
            'amount_display': f"{top_row['amount']:,.2f}",
            'transaction_count': top_row['transaction_count'],
            'share_percent': _percentage(top_row['amount'], classified_spending),
        }

    monthly_rows = list(
        currency_transactions.annotate(
            month=TruncMonth('transaction_date', tzinfo=local_timezone),
        )
        .values('month')
        .annotate(
            recorded_credits=Sum(
                'amount',
                filter=Q(direction=Transaction.Direction.CREDIT),
                default=ZERO,
            ),
            recorded_debits=Sum(
                'amount',
                filter=Q(direction=Transaction.Direction.DEBIT),
                default=ZERO,
            ),
            transaction_count=Count('pk'),
        )
        .order_by('month')
    )
    spending_month_rows = list(
        _classified_spending(currency_transactions)
        .annotate(month=TruncMonth('transaction_date', tzinfo=local_timezone))
        .values('month')
        .annotate(amount=Sum('amount'))
        .order_by('month')
    )
    spending_by_month = {
        row['month'].month: row['amount']
        for row in spending_month_rows
    }
    spending_maximum = max(spending_by_month.values(), default=ZERO)
    monthly_maximum = max(
        (
            max(row['recorded_credits'], row['recorded_debits'])
            for row in monthly_rows
        ),
        default=ZERO,
    )
    count_maximum = max(
        (row['transaction_count'] for row in monthly_rows),
        default=0,
    )
    monthly_activity = []
    for row in monthly_rows:
        month_number = row['month'].month
        monthly_activity.append({
            'number': month_number,
            'label': date(year, month_number, 1).strftime('%b'),
            'full_label': date(year, month_number, 1).strftime('%B'),
            'recorded_credits': row['recorded_credits'],
            'recorded_credits_display': f"{row['recorded_credits']:,.2f}",
            'credits_height': _bar_height(
                row['recorded_credits'],
                monthly_maximum,
            ),
            'recorded_debits': row['recorded_debits'],
            'recorded_debits_display': f"{row['recorded_debits']:,.2f}",
            'debits_height': _bar_height(
                row['recorded_debits'],
                monthly_maximum,
            ),
            'transaction_count': row['transaction_count'],
            'count_height': _bar_height(
                Decimal(row['transaction_count']),
                Decimal(count_maximum),
            ),
            'classified_spending': spending_by_month.get(month_number, ZERO),
            'classified_spending_display': (
                f"{spending_by_month.get(month_number, ZERO):,.2f}"
            ),
            'classified_spending_height': _bar_height(
                spending_by_month.get(month_number, ZERO),
                spending_maximum,
            ),
        })

    peak_month = None
    if spending_month_rows:
        peak_row = max(
            spending_month_rows,
            key=lambda row: (
                row['amount'],
                -row['month'].month,
            ),
        )
        peak_amount = peak_row['amount']
        if peak_amount > ZERO:
            peak_month_number = peak_row['month'].month
            activity_month_count = len(monthly_rows)
            monthly_average = (
                classified_spending / activity_month_count
                if activity_month_count
                else ZERO
            )
            peak_month = {
                'number': peak_month_number,
                'label': date(year, peak_month_number, 1).strftime('%B'),
                'amount': peak_amount,
                'amount_display': f'{peak_amount:,.2f}',
                'monthly_average': monthly_average,
                'monthly_average_display': f'{monthly_average:,.2f}',
                'activity_month_count': activity_month_count,
            }

    plot_twist = None
    changes = []
    for month_number in range(2, 13):
        previous = spending_by_month.get(month_number - 1, ZERO)
        current = spending_by_month.get(month_number, ZERO)
        if previous <= ZERO or current <= ZERO or previous == current:
            continue
        difference = current - previous
        changes.append({
            'previous_number': month_number - 1,
            'current_number': month_number,
            'previous_label': date(
                year,
                month_number - 1,
                1,
            ).strftime('%B'),
            'current_label': date(year, month_number, 1).strftime('%B'),
            'previous_amount': previous,
            'previous_amount_display': f'{previous:,.2f}',
            'current_amount': current,
            'current_amount_display': f'{current:,.2f}',
            'change_amount': abs(difference),
            'change_amount_display': f'{abs(difference):,.2f}',
            'change_direction': 'up' if difference > ZERO else 'down',
            'change_percent': (abs(difference) * 100 / previous).quantize(
                Decimal('1'),
                rounding=ROUND_HALF_UP,
            ),
        })
    if changes:
        plot_twist = max(
            changes,
            key=lambda row: (
                row['change_amount'],
                -row['current_number'],
            ),
        )

    day_rows = list(
        currency_transactions.annotate(
            day=TruncDate('transaction_date', tzinfo=local_timezone),
        )
        .values('day')
        .annotate(
            transaction_count=Count('pk'),
            recorded_credits=Sum(
                'amount',
                filter=Q(direction=Transaction.Direction.CREDIT),
                default=ZERO,
            ),
            recorded_debits=Sum(
                'amount',
                filter=Q(direction=Transaction.Direction.DEBIT),
                default=ZERO,
            ),
        )
        .order_by('-transaction_count', 'day')
    )
    busiest_day = None
    if day_rows:
        row = day_rows[0]
        busiest_day = {
            'date': row['day'],
            'transaction_count': row['transaction_count'],
            'recorded_credits': row['recorded_credits'],
            'recorded_credits_display': f"{row['recorded_credits']:,.2f}",
            'recorded_debits': row['recorded_debits'],
            'recorded_debits_display': f"{row['recorded_debits']:,.2f}",
        }

    weekday_rows = {
        row['weekday']: row['transaction_count']
        for row in currency_transactions.annotate(
            weekday=ExtractWeekDay(
                'transaction_date',
                tzinfo=local_timezone,
            ),
        )
        .values('weekday')
        .annotate(transaction_count=Count('pk'))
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

    (
        highest_total_destination,
        most_frequent_destination,
        recipient_rankings,
    ) = _transfer_destination_stories(currency_transactions)
    largest_transfer_transaction = currency_transactions.filter(
        direction=Transaction.Direction.DEBIT,
        category=Transaction.Category.TRANSFERS,
        amount__gt=ZERO,
    ).order_by(
        '-amount',
        'transaction_date',
        'pk',
    ).first()
    largest_transfer = None
    if largest_transfer_transaction:
        largest_transfer = _transaction_moment(largest_transfer_transaction)
        largest_transfer['recipient'] = (
            _recipient_label(largest_transfer_transaction.description)
        )

    largest_debit_transaction = currency_transactions.filter(
        direction=Transaction.Direction.DEBIT,
        amount__gt=ZERO,
    ).order_by(
        '-amount',
        'transaction_date',
        'pk',
    ).first()
    largest_debit = (
        _transaction_moment(largest_debit_transaction)
        if largest_debit_transaction
        else None
    )
    largest_credit_transaction = currency_transactions.filter(
        direction=Transaction.Direction.CREDIT,
        amount__gt=ZERO,
    ).order_by(
        '-amount',
        'transaction_date',
        'pk',
    ).first()
    largest_credit = (
        _transaction_moment(largest_credit_transaction)
        if largest_credit_transaction
        else None
    )

    timestamp_totals = currency_transactions.filter(
        has_time=True,
    ).annotate(
        local_hour=ExtractHour('transaction_date', tzinfo=local_timezone),
    ).aggregate(
        timestamped_count=Count('pk'),
        after_dark_count=Count(
            'pk',
            filter=Q(local_hour__gte=22) | Q(local_hour__lt=5),
        ),
        after_dark_credits=Count(
            'pk',
            filter=(
                Q(local_hour__gte=22)
                | Q(local_hour__lt=5)
            ) & Q(direction=Transaction.Direction.CREDIT),
        ),
        after_dark_debits=Count(
            'pk',
            filter=(
                Q(local_hour__gte=22)
                | Q(local_hour__lt=5)
            ) & Q(direction=Transaction.Direction.DEBIT),
        ),
    )
    after_dark = None
    if timestamp_totals['after_dark_count']:
        after_dark = {
            'transaction_count': timestamp_totals['after_dark_count'],
            'timestamped_count': timestamp_totals['timestamped_count'],
            'share_percent': _percentage(
                timestamp_totals['after_dark_count'],
                timestamp_totals['timestamped_count'],
            ),
            'recorded_credits_count': timestamp_totals['after_dark_credits'],
            'recorded_debits_count': timestamp_totals['after_dark_debits'],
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
    weekend_count = weekday_rows.get(1, 0) + weekday_rows.get(7, 0)
    weekend_share = _percentage(weekend_count, totals['transaction_count'])
    personality_candidates = []
    if totals['transaction_count'] >= 10 and weekend_share >= 35:
        personality_candidates.append({
            'label': 'The Weekend Person',
            'detail': (
                f"{weekend_share}% of your recorded transactions landed on "
                'weekends.'
            ),
            'score': Decimal(weekend_share),
        })
    if totals['transfer_out_count'] >= 5:
        transfer_share = _percentage(
            totals['transfer_out_count'],
            totals['transaction_count'],
        )
        personality_candidates.append({
            'label': 'The Frequent Mover',
            'detail': (
                f"You made {totals['transfer_out_count']} recorded outgoing "
                'transfers.'
            ),
            'score': Decimal(transfer_share),
        })
    if after_dark and (
        after_dark['transaction_count'] >= 3
        and after_dark['share_percent'] >= 20
    ):
        personality_candidates.append({
            'label': 'The Midnight Mover',
            'detail': (
                f"{after_dark['transaction_count']} recorded transactions "
                'landed between 10 PM and 5 AM.'
            ),
            'score': Decimal(after_dark['share_percent']),
        })
    if totals['active_months'] >= 8:
        personality_candidates.append({
            'label': 'The Regular',
            'detail': (
                f"You had recorded activity across "
                f"{totals['active_months']} different months."
            ),
            'score': Decimal(totals['active_months']),
        })
    personality = sorted(
        personality_candidates,
        key=lambda item: (-item['score'], item['label']),
    )[:2]

    story = {
        'year': year,
        'currency': currency,
        'currency_count': currency_count,
        'recorded_credits': totals['recorded_credits'],
        'recorded_credits_display': f"{totals['recorded_credits']:,.2f}",
        'recorded_debits': totals['recorded_debits'],
        'recorded_debits_display': f"{totals['recorded_debits']:,.2f}",
        'transfer_out': totals['transfer_out'],
        'transaction_count': totals['transaction_count'],
        'active_days': totals['active_days'],
        'active_months': totals['active_months'],
        'period': period,
        'classified_spending': classified_spending,
        'classified_spending_display': f'{classified_spending:,.2f}',
        'top_category': top_category,
        'monthly_activity': monthly_activity,
        'peak_spending_month': peak_month,
        'busiest_day': busiest_day,
        'weekday_activity': weekday_activity,
        'most_active_month': most_active_month,
        'largest_debit': largest_debit,
        'largest_credit': largest_credit,
        'largest_transfer': largest_transfer,
        'highest_total_destination': highest_total_destination,
        'most_frequent_destination': most_frequent_destination,
        'recipient_rankings': recipient_rankings,
        'after_dark': after_dark,
        'plot_twist': plot_twist,
        'personality': personality,
    }

    slides = [
        {
            'kind': 'opening',
            'year': year,
            'currency': currency,
            'currency_count': currency_count,
            'transaction_count': totals['transaction_count'],
            'active_months': totals['active_months'],
            'period': period,
        },
        {
            'kind': 'big-picture',
            'currency': currency,
            'recorded_credits': totals['recorded_credits'],
            'recorded_credits_display': story['recorded_credits_display'],
            'recorded_debits': totals['recorded_debits'],
            'recorded_debits_display': story['recorded_debits_display'],
            'transaction_count': totals['transaction_count'],
        },
    ]
    if largest_debit:
        slides.append({'kind': 'largest-debit', **largest_debit})
    if largest_credit:
        slides.append({'kind': 'largest-credit', **largest_credit})
    if largest_transfer:
        slides.append({'kind': 'largest-transfer', **largest_transfer})
    if recipient_rankings:
        slides.append({
            'kind': 'recipients',
            'rankings': recipient_rankings,
            'most_frequent': most_frequent_destination,
            'highest_total': highest_total_destination,
        })
    if busiest_day:
        slides.append({'kind': 'busiest-day', **busiest_day})
    if top_category:
        slides.append({
            'kind': 'spending-category',
            'category': top_category,
            'classified_spending_display': story['classified_spending_display'],
        })
    if peak_month:
        slides.append({
            'kind': 'expensive-month',
            **peak_month,
            'months': monthly_activity,
        })
    if after_dark:
        slides.append({'kind': 'after-dark', **after_dark})
    if monthly_activity:
        slides.append({
            'kind': 'monthly-rhythm',
            'months': monthly_activity,
            'busiest_month': most_active_month,
        })
    if plot_twist:
        slides.append({'kind': 'plot-twist', **plot_twist})
    if personality:
        slides.append({'kind': 'personality', 'observations': personality})
    slides.append({
        'kind': 'finale',
        'year': year,
        'currency': currency,
        'recorded_credits': story['recorded_credits'],
        'recorded_credits_display': story['recorded_credits_display'],
        'recorded_debits': story['recorded_debits'],
        'recorded_debits_display': story['recorded_debits_display'],
        'transaction_count': totals['transaction_count'],
        'period': period,
        'largest_debit': largest_debit,
        'top_category': top_category,
        'most_frequent_destination': most_frequent_destination,
    })
    story['slides'] = slides
    story['slide_count'] = len(slides)
    return story


def build_wrapped_stories(guest_session_hash, year):
    if not guest_session_hash:
        return []

    transactions = _eligible_transactions(guest_session_hash)
    local_year = ExtractYear(
        'transaction_date',
        tzinfo=timezone.get_current_timezone(),
    )
    year_transactions = transactions.annotate(year=local_year).filter(year=year)
    currencies = list(year_transactions.values_list(
        'currency',
        flat=True,
    ).distinct().order_by('currency'))
    return [
        _currency_story(
            year_transactions,
            year,
            currency,
            len(currencies),
        )
        for currency in currencies
    ]
