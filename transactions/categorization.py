import re

from .models import Transaction

_RULES = (
    (Transaction.Category.REFUNDS, (
        'refund', 'reversal', 'reversed', 'chargeback', 'returned payment',
    )),
    (Transaction.Category.SAVINGS, (
        'savings transfer', 'savings deposit', 'savings contribution',
        'fixed deposit', 'piggyvest savings', 'cowrywise savings',
    )),
    (Transaction.Category.BANK_FEES, (
        'bank fee', 'bank charge', 'service charge', 'transaction fee',
        'sms alert fee', 'stamp duty', 'maintenance fee',
    )),
    (Transaction.Category.TRANSFERS, (
        'bank transfer', 'fund transfer', 'transfer to', 'transfer from',
        'sent to', 'received from', 'p2p',
    )),
    (Transaction.Category.BETTING, (
        'bet9ja', 'betking', 'nairabet', 'sportybet', 'betway',
        '1xbet', 'betting', 'sportsbook',
    )),
    (Transaction.Category.AIRTIME_DATA, (
        'airtime', 'data bundle', 'data purchase', 'recharge', 'top up',
    )),
    (Transaction.Category.BILLS, (
        'electricity', 'power bill', 'ikedc', 'ekedc', 'aedc', 'dstv',
        'gotv', 'startimes', 'water bill', 'internet subscription',
    )),
    (Transaction.Category.HOUSING, (
        'house rent', 'rent payment', 'landlord', 'accommodation',
    )),
    (Transaction.Category.EDUCATION, (
        'school fees', 'tuition', 'exam registration', 'school payment',
    )),
    (Transaction.Category.FOOD, (
        'uber eats', 'bolt food', 'restaurant', 'groceries', 'grocery',
        'supermarket', 'shoprite', 'spar', 'eatery', 'bakery', 'food',
        'cafe', 'market',
    )),
    (Transaction.Category.TRANSPORT, (
        'uber', 'bolt', 'yango', 'indrive', 'fuel', 'petrol', 'danfo',
        'taxi', 'bus fare', 'transport',
    )),
    (Transaction.Category.HEALTH, (
        'pharmacy', 'hospital', 'clinic', 'medical', 'health', 'laboratory',
    )),
    (Transaction.Category.ENTERTAINMENT, (
        'netflix', 'spotify', 'showmax', 'cinema', 'movie ticket',
        'youtube premium', 'gaming',
    )),
    (Transaction.Category.CASH, (
        'atm withdrawal', 'cash withdrawal', 'cash out',
    )),
    (Transaction.Category.SHOPPING, (
        'jumia', 'amazon', 'clothing', 'fashion', 'online shop', 'shopping',
    )),
)

_INCOME_TERMS = ('salary', 'payroll', 'wages', 'interest earned', 'dividend')


def _normalise_description(description):
    return re.sub(r'[^a-z0-9]+', ' ', description.casefold()).strip()


def suggest_category(description, direction):
    normalized = f' {_normalise_description(description)} '
    if direction == Transaction.Direction.CREDIT and any(
        f' {_normalise_description(term)} ' in normalized
        for term in _INCOME_TERMS
    ):
        return Transaction.Category.INCOME

    for category, terms in _RULES:
        if any(f' {_normalise_description(term)} ' in normalized for term in terms):
            return category
    return Transaction.Category.UNCATEGORIZED
