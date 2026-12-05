from django.shortcuts import render
from django.views.decorators.cache import never_cache

from statements.guest import get_guest_session_hash

from .services import (
    build_wrapped_stories,
    get_wrapped_currencies,
    get_wrapped_years,
)


@never_cache
def overview(request):
    guest_session_hash = get_guest_session_hash(request)
    years = get_wrapped_years(guest_session_hash)
    requested_year = request.GET.get('year')
    selection_error = ''

    if requested_year is None:
        selected_year = years[0] if years else None
    else:
        try:
            selected_year = int(requested_year)
        except ValueError:
            selected_year = None
            selection_error = 'Choose a year from your available statement data.'
        if selected_year not in years:
            selected_year = None
            selection_error = 'Choose a year from your available statement data.'

    currencies = (
        get_wrapped_currencies(guest_session_hash, selected_year)
        if selected_year is not None
        else []
    )
    requested_currency = request.GET.get('currency')
    if requested_currency is None:
        selected_currency = currencies[0] if currencies else None
    elif requested_currency in currencies:
        selected_currency = requested_currency
    else:
        selected_currency = None
        if not selection_error:
            selection_error = 'Choose a currency available for that year.'

    stories = (
        build_wrapped_stories(guest_session_hash, selected_year)
        if selected_year is not None and selected_currency is not None
        and not selection_error
        else []
    )
    story = next(
        (
            currency_story for currency_story in stories
            if currency_story['currency'] == selected_currency
        ),
        None,
    )
    return render(request, 'wrapped/overview.html', {
        'years': years,
        'selected_year': selected_year,
        'currencies': currencies,
        'selected_currency': selected_currency,
        'story': story,
        'selection_error': selection_error,
    })
