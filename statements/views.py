from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.crypto import salted_hmac

from transactions.models import Transaction

from .forms import StatementUploadForm
from .models import StatementImport
from .services import InvalidStatementState, confirm_statement as confirm_import
from .services import process_statement as process_import


def _guest_session_hash(request, *, create=False):
    session_key = request.session.session_key
    if session_key is None and create:
        request.session.create()
        request.session['statement_guest_initialized'] = True
        session_key = request.session.session_key
    if session_key is None:
        return None
    return salted_hmac(
        'statements.guest_session',
        session_key,
        secret=settings.SECRET_KEY,
    ).hexdigest()


def upload_statement(request):
    if request.method == 'POST':
        form = StatementUploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded_file = form.cleaned_data['statement_file']
            statement = StatementImport(
                guest_session_hash=_guest_session_hash(request, create=True),
                institution=form.cleaned_data['institution'],
                original_filename=uploaded_file.name,
                file_format=uploaded_file.name.rsplit('.', 1)[-1].lower(),
                size_bytes=uploaded_file.size,
                uploaded_file=uploaded_file,
            )
            statement.save()
            return redirect('statements:detail', pk=statement.pk)
    else:
        form = StatementUploadForm()

    return render(request, 'statements/upload.html', {
        'form': form,
        'max_upload_size_mb': settings.MAX_STATEMENT_UPLOAD_BYTES // (1024 * 1024),
    })


def statement_detail(request, pk):
    guest_hash = _guest_session_hash(request)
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
    })


def process_statement(request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=_guest_session_hash(request),
    )
    try:
        process_import(statement)
    except InvalidStatementState as error:
        messages.error(request, str(error))
    return redirect('statements:detail', pk=statement.pk)


def confirm_statement(request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=_guest_session_hash(request),
    )
    try:
        confirm_import(statement)
    except InvalidStatementState as error:
        messages.error(request, str(error))
    return redirect('statements:detail', pk=statement.pk)


def delete_statement(request, pk):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    guest_hash = _guest_session_hash(request)
    statement = get_object_or_404(
        StatementImport,
        pk=pk,
        guest_session_hash=guest_hash,
    )
    statement.uploaded_file.delete(save=False)
    statement.delete()
    messages.success(request, 'Your statement upload has been deleted.')
    return redirect('statements:upload')
