from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from statements.guest import get_guest_session_hash
from statements.models import StatementImport

from .forms import TransactionCorrectionForm
from .models import Transaction


def update_transaction(request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    editable_states = (
        Q(
            statement__status=StatementImport.Status.PREVIEW,
            is_confirmed=False,
        )
        | Q(
            statement__status=StatementImport.Status.IMPORTED,
            is_confirmed=True,
        )
    )
    transaction = get_object_or_404(
        Transaction.objects.select_related('statement').filter(editable_states),
        pk=pk,
        statement__guest_session_hash=get_guest_session_hash(request),
        is_duplicate=False,
    )
    form = TransactionCorrectionForm(request.POST, instance=transaction)
    original_category = transaction.category
    if form.is_valid():
        category_changed = form.cleaned_data['category'] != original_category
        transaction = form.save(commit=False)
        if category_changed:
            transaction.category_source = Transaction.CategorySource.MANUAL
        transaction.save(update_fields=(
            'category',
            'category_source',
            'display_description',
        ))
        messages.success(request, 'Your transaction correction has been saved.')
    else:
        errors = '; '.join(
            str(error)
            for field_errors in form.errors.values()
            for error in field_errors
        )
        messages.error(request, f'Could not save your correction: {errors}')

    detail_url = reverse(
        'statements:detail',
        kwargs={'pk': transaction.statement.pk},
    )
    page = request.POST.get('page', '')
    if page.isdecimal() and int(page) > 1:
        detail_url = f'{detail_url}?page={int(page)}'
    return redirect(detail_url)
