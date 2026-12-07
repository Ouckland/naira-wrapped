from django.db import transaction
from django.utils import timezone

from transactions.categorization import suggest_category
from transactions.models import Transaction

from .models import StatementImport
from .parsers import ParserError, parse_tabular_statement


class InvalidStatementState(ValueError):
    pass


def _existing_reference_keys(statement, references):
    existing = set()
    references = sorted(references)
    for offset in range(0, len(references), 500):
        batch = references[offset:offset + 500]
        rows = Transaction.objects.filter(
            statement__guest_session_hash=statement.guest_session_hash,
            statement__institution=statement.institution,
            is_confirmed=True,
            external_reference__in=batch,
        ).values_list(
            'external_reference',
            'transaction_date',
            'amount',
            'direction',
            'currency',
        )
        existing.update(rows)
    return existing


def process_statement(statement):
    with transaction.atomic():
        claimed = StatementImport.objects.filter(
            pk=statement.pk,
            status=StatementImport.Status.UPLOADED,
        ).update(status=StatementImport.Status.PROCESSING)
        if not claimed:
            raise InvalidStatementState(
                'Only newly uploaded statements can be processed.'
            )
        statement.refresh_from_db()
        try:
            result = parse_tabular_statement(statement)
        except ParserError as error:
            statement.status = StatementImport.Status.FAILED
            statement.processing_error = str(error)
            statement.processed_at = timezone.now()
            statement.save(update_fields=('status', 'processing_error', 'processed_at'))
            return statement

        references = {
            row.external_reference
            for row in result.transactions
            if row.external_reference
        }
        duplicate_keys = _existing_reference_keys(statement, references)
        seen_keys = set()
        transactions = []
        for row in result.transactions:
            duplicate_key = (
                row.external_reference,
                row.transaction_date,
                row.amount,
                row.direction,
                row.currency,
            )
            is_duplicate = bool(row.external_reference) and (
                duplicate_key in duplicate_keys or duplicate_key in seen_keys
            )
            if row.external_reference:
                seen_keys.add(duplicate_key)
            category = suggest_category(row.description, row.direction)
            transactions.append(Transaction(
                statement=statement,
                source_row=row.source_row,
                transaction_date=row.transaction_date,
                has_time=row.has_time,
                description=row.description,
                amount=row.amount,
                direction=row.direction,
                currency=row.currency,
                external_reference=row.external_reference,
                category=category,
                category_source=(
                    Transaction.CategorySource.RULE
                    if category != Transaction.Category.UNCATEGORIZED
                    else Transaction.CategorySource.UNASSIGNED
                ),
                balance_after=row.balance_after,
                is_duplicate=is_duplicate,
            ))

        Transaction.objects.bulk_create(transactions, batch_size=1000)
        statement.parsed_transaction_count = len(transactions)
        statement.rejected_row_count = result.rejected_row_count
        statement.validation_errors = [
            {'row': error.source_row, 'message': error.message}
            for error in result.errors
        ]
        statement.status = (
            StatementImport.Status.PREVIEW
            if transactions
            else StatementImport.Status.FAILED
        )
        statement.processing_error = (
            '' if transactions else 'No valid transactions were found.'
        )
        statement.processed_at = timezone.now()
        statement.save(update_fields=(
            'parsed_transaction_count',
            'rejected_row_count',
            'validation_errors',
            'status',
            'processing_error',
            'processed_at',
        ))
    return statement


def confirm_statement(statement):
    with transaction.atomic():
        claimed = StatementImport.objects.filter(
            pk=statement.pk,
            status=StatementImport.Status.PREVIEW,
        ).update(
            status=StatementImport.Status.IMPORTED,
            confirmed_at=timezone.now(),
        )
        if not claimed:
            raise InvalidStatementState(
                'Only statements ready for review can be confirmed.'
            )
        statement.imported_transaction_count = Transaction.objects.filter(
            statement=statement,
            is_duplicate=False,
        ).update(is_confirmed=True)
        StatementImport.objects.filter(pk=statement.pk).update(
            imported_transaction_count=statement.imported_transaction_count,
        )
        statement.refresh_from_db()
    return statement
