from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.cache import never_cache

from transactions.models import Transaction

from .forms import StatementUploadForm
from .guest import get_guest_session_hash
from .models import StatementImport
from .services import InvalidStatementState, confirm_statement as confirm_import
from .services import process_statement as process_import


def upload_statement(request):
    if request.method == 'POST':
        form = StatementUploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded_file = form.cleaned_data['statement_file']
            statement = StatementImport(
                guest_session_hash=get_guest_session_hash(request, create=True),
                institution=form.cleaned_data['institution'],
                original_filename=uploaded_file.name,
                file_format=uploaded_file.name.rsplit('.', 1)[-1].lower(),
                size_bytes=uploaded_file.size,
                uploaded_file=uploaded_file,
            )
            statement.save()
            return redirect('statements:unravel', pk=statement.pk)
    else:
        form = StatementUploadForm()

    return render(request, 'statements/upload.html', {
        'form': form,
        'max_upload_size_mb': settings.MAX_STATEMENT_UPLOAD_BYTES // (1024 * 1024),
    })


@never_cache
def unravel_statement(request, pk):
    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=get_guest_session_hash(request),
    )
    if statement.status == StatementImport.Status.IMPORTED:
        return redirect('analytics:overview')
    if statement.status not in (
        StatementImport.Status.UPLOADED,
        StatementImport.Status.PROCESSING,
    ):
        return redirect('statements:detail', pk=statement.pk)
    return render(request, 'statements/unravel.html', {
        'statement': statement,
    })


def statement_detail(request, pk):
    guest_hash = get_guest_session_hash(request)
    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=guest_hash,
    )
    transactions = Paginator(
        Transaction.objects.filter(statement=statement),
        100,
    ).get_page(
        request.GET.get('page')
    )
    return render(request, 'statements/detail.html', {
        'statement': statement,
        'transactions': transactions,
        'category_choices': Transaction.Category.choices,
    })


def process_statement(request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=get_guest_session_hash(request),
    )
    auto_confirm = request.POST.get('auto_confirm') == '1'
    try:
        process_import(statement)
        if auto_confirm and statement.status == StatementImport.Status.PREVIEW:
            confirm_import(statement)
    except InvalidStatementState as error:
        messages.error(request, str(error))
        statement.refresh_from_db()

    if auto_confirm:
        if statement.status == StatementImport.Status.IMPORTED:
            detail_url = reverse(
                'statements:detail',
                kwargs={'pk': statement.pk},
            )
            if statement.rejected_row_count:
                messages.warning(
                    request,
                    format_html(
                        'Your Wrapped is ready. {} statement row{} could not be '
                        'read. <a href="{}">Review or correct this import</a>.',
                        statement.rejected_row_count,
                        '' if statement.rejected_row_count == 1 else 's',
                        detail_url,
                    ),
                )
            elif statement.imported_transaction_count:
                messages.success(
                    request,
                    format_html(
                        'Your financial snapshot is ready. '
                        '<a href="{}">Review or correct this import</a>.',
                        detail_url,
                    ),
                )
            else:
                messages.warning(
                    request,
                    format_html(
                        'This statement added no new transactions. '
                        'Your existing snapshot is shown. '
                        '<a href="{}">Review this import</a>.',
                        detail_url,
                    ),
                )
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'redirect_url': reverse('analytics:overview'),
                })
            return redirect('analytics:overview')

        statement.refresh_from_db()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'redirect_url': reverse(
                    'statements:detail',
                    kwargs={'pk': statement.pk},
                ),
            }, status=422)
    return redirect('statements:detail', pk=statement.pk)


def confirm_statement(request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=get_guest_session_hash(request),
    )
    try:
        confirm_import(statement)
    except InvalidStatementState as error:
        messages.error(request, str(error))
    return redirect('statements:detail', pk=statement.pk)


def delete_statement(request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    guest_hash = get_guest_session_hash(request)
    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=guest_hash,
    )
    statement.uploaded_file.delete(save=False)
    statement.delete()
    messages.success(request, 'Your statement upload has been deleted.')
    return redirect('statements:upload')
