import csv
import io
import re
import zipfile
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import PurePath
from typing import Any

from django.utils import timezone
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from statements.models import StatementImport

from .base import ParseResult, ParsedTransaction, ParserError, RowError

MAX_ROWS = 50_000
MAX_COLUMNS = 100
MAX_REPORTED_ERRORS = 500
MAX_EXPANDED_XLSX_BYTES = 100 * 1024 * 1024
HEADER_SCAN_ROWS = 20

HEADER_ALIASES = {
    'date': {
        'date', 'transactiondate', 'transdate', 'valuedate',
        'transactiondatetime', 'datetime',
    },
    'description': {
        'description', 'narration', 'remark', 'remarks',
        'transactiondetails', 'details', 'transactiondescription',
        'particulars',
    },
    'amount': {
        'amount', 'amountngn', 'transactionamount', 'transactionamountngn',
        'transactionamt', 'transactionamtngn',
    },
    'debit': {
        'debit', 'debitamount', 'debitngn', 'withdrawal', 'withdrawals',
        'moneyout',
    },
    'credit': {
        'credit', 'creditamount', 'creditngn', 'deposit', 'deposits', 'moneyin',
    },
    'direction': {'type', 'transactiontype', 'direction', 'drcr'},
    'reference': {
        'reference', 'referenceno', 'transactionreference',
        'transactionid', 'transactionref', 'refno',
    },
    'balance': {'balance', 'balanceafter', 'runningbalance'},
    'currency': {'currency', 'currencycode'},
}

DIRECTION_ALIASES = {
    'debit': 'debit',
    'dr': 'debit',
    'withdrawal': 'debit',
    'withdrawalout': 'debit',
    'moneyout': 'debit',
    'sent': 'debit',
    'transferout': 'debit',
    'credit': 'credit',
    'cr': 'credit',
    'deposit': 'credit',
    'moneyin': 'credit',
    'received': 'credit',
    'transferin': 'credit',
    'refund': 'credit',
}


def _normalise_header(value: Any) -> str:
    return re.sub(r'[^a-z0-9]', '', str(value or '').casefold())


def _find_header(rows: list[tuple[Any, ...]]) -> tuple[int, dict[str, int]]:
    aliases = {
        key: {_normalise_header(alias) for alias in values}
        for key, values in HEADER_ALIASES.items()
    }

    for row_index, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        columns: dict[str, int] = {}
        for column_index, value in enumerate(row):
            normalized = _normalise_header(value)
            for field, names in aliases.items():
                if normalized in names and field not in columns:
                    columns[field] = column_index

        has_amount = 'amount' in columns or {'debit', 'credit'} <= columns.keys()
        if {'date', 'description'} <= columns.keys() and has_amount:
            return row_index, columns

    raise ParserError(
        'Could not find transaction date, description, and amount columns in the first 20 rows.'
    )


def _parse_decimal(value: Any, field_label: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f'{field_label} is missing or invalid.')

    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, (int, float)):
        amount = Decimal(str(value))
    else:
        text = re.sub(r'(?i)NGN\s*', '', str(value).strip()).replace('₦', '')
        negative_parentheses = text.startswith('(') and text.endswith(')')
        if negative_parentheses:
            text = text[1:-1].strip()
        text = text.replace(' ', '')
        if ',' in text:
            if not re.fullmatch(r'[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?', text):
                raise ValueError(f'{field_label} has invalid comma separators.')
            text = text.replace(',', '')
        try:
            amount = Decimal(text)
        except InvalidOperation as error:
            raise ValueError(f'{field_label} is not a valid number.') from error
        if negative_parentheses:
            amount = -amount

    if not amount.is_finite():
        raise ValueError(f'{field_label} must be a finite number.')
    if amount.copy_abs() >= Decimal('1e16'):
        raise ValueError(f'{field_label} is too large.')
    if amount != amount.quantize(Decimal('0.01')):
        raise ValueError(f'{field_label} has more than two decimal places.')
    return amount


def _parse_date(value: Any) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, date):
        result = datetime.combine(value, time.min)
    else:
        text = str(value or '').strip()
        result = None
        iso_text = text[:-1] + '+00:00' if text.endswith('Z') else text
        try:
            result = datetime.fromisoformat(iso_text)
        except ValueError:
            for date_format in (
                '%d/%m/%Y %H:%M:%S',
                '%d/%m/%Y %H:%M',
                '%d/%m/%Y',
                '%d-%m-%Y %H:%M:%S',
                '%d-%m-%Y %H:%M',
                '%d-%m-%Y',
                '%d %b %Y %H:%M:%S',
                '%d %b %Y %H:%M',
                '%d %b %Y',
            ):
                try:
                    result = datetime.strptime(text, date_format)
                    break
                except ValueError:
                    continue
        if result is None:
            raise ValueError('Transaction date is missing or uses an unsupported format.')

    if timezone.is_naive(result):
        result = timezone.make_aware(result, timezone.get_current_timezone())
    return result


def _has_explicit_time(value: Any) -> bool:
    if isinstance(value, datetime):
        return value.time().replace(tzinfo=None) != time.min
    if isinstance(value, date):
        return False
    return bool(re.search(r'\b\d{1,2}:\d{2}(?::\d{2})?\b', str(value or '')))


def _row_value(row: tuple[Any, ...], columns: dict[str, int], field: str) -> Any:
    index = columns.get(field)
    return row[index] if index is not None and index < len(row) else None


def _parse_direction(value: Any) -> str | None:
    if value is None or not str(value).strip():
        return None
    return DIRECTION_ALIASES.get(_normalise_header(value))


def _is_empty_split_amount(value: Any) -> bool:
    return value is None or not str(value).strip() or str(value).strip() == '--'


def _parse_row(
    row: tuple[Any, ...],
    columns: dict[str, int],
    source_row: int,
) -> ParsedTransaction | None:
    if not any(value is not None and str(value).strip() for value in row):
        return None

    date_value = _row_value(row, columns, 'date')
    description_value = _row_value(row, columns, 'description')
    description = str(description_value or '').strip()
    if not description:
        raise ValueError('Description is missing.')
    if len(description) > 500:
        raise ValueError('Description exceeds 500 characters.')

    transaction_date = _parse_date(date_value)
    has_time = _has_explicit_time(date_value)
    debit_value = _row_value(row, columns, 'debit')
    credit_value = _row_value(row, columns, 'credit')
    direction: str

    if 'amount' not in columns:
        debit = (
            _parse_decimal(debit_value, 'Debit amount')
            if not _is_empty_split_amount(debit_value)
            else Decimal('0')
        )
        credit = (
            _parse_decimal(credit_value, 'Credit amount')
            if not _is_empty_split_amount(credit_value)
            else Decimal('0')
        )
        if debit < 0 or credit < 0:
            raise ValueError('Debit and credit columns must contain positive amounts.')
        if debit and credit:
            raise ValueError('Both debit and credit amounts are present.')
        amount = debit or credit
        direction = 'debit' if debit else 'credit'
    else:
        signed_amount = _parse_decimal(_row_value(row, columns, 'amount'), 'Amount')
        direction_value = _parse_direction(_row_value(row, columns, 'direction'))
        if direction_value is None:
            if signed_amount < 0:
                direction = 'debit'
            else:
                raise ValueError('A positive amount needs a Debit/Credit direction.')
        else:
            direction = direction_value
            if signed_amount < 0 and direction != 'debit':
                raise ValueError('Amount sign conflicts with the transaction direction.')
        amount = abs(signed_amount)

    if amount <= 0:
        raise ValueError('Transaction amount must be greater than zero.')

    currency_value = _row_value(row, columns, 'currency')
    currency = str(currency_value or 'NGN').strip().upper()
    if not re.fullmatch(r'[A-Z]{3}', currency):
        raise ValueError('Currency must be a three-letter code.')

    reference = str(_row_value(row, columns, 'reference') or '').strip()
    if len(reference) > 255:
        raise ValueError('Transaction reference exceeds 255 characters.')

    balance_value = _row_value(row, columns, 'balance')
    balance = (
        _parse_decimal(balance_value, 'Balance')
        if balance_value is not None and str(balance_value).strip()
        else None
    )

    return ParsedTransaction(
        source_row=source_row,
        transaction_date=transaction_date,
        has_time=has_time,
        description=description,
        amount=amount,
        direction=direction,
        currency=currency,
        external_reference=reference,
        balance_after=balance,
    )


def _parse_rows(rows: list[tuple[Any, ...]]) -> ParseResult:
    if not rows:
        raise ParserError('The statement contains no rows.')
    if max((len(row) for row in rows), default=0) > MAX_COLUMNS:
        raise ParserError(f'The statement exceeds the {MAX_COLUMNS}-column limit.')
    if len(rows) > MAX_ROWS + HEADER_SCAN_ROWS:
        raise ParserError(f'The statement exceeds the {MAX_ROWS}-row limit.')

    header_index, columns = _find_header(rows)
    if len(rows) - header_index - 1 > MAX_ROWS:
        raise ParserError(f'The statement exceeds the {MAX_ROWS}-row limit.')
    transactions = []
    errors = []
    rejected_row_count = 0
    for row_index, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        try:
            parsed = _parse_row(row, columns, row_index)
        except ValueError as error:
            errors.append(RowError(row_index, str(error)))
            rejected_row_count += 1
            continue
        if parsed is not None:
            transactions.append(parsed)

    if not transactions and not errors:
        raise ParserError('No transaction rows were found below the column headings.')
    if len(errors) > MAX_REPORTED_ERRORS:
        errors = errors[:MAX_REPORTED_ERRORS]
        errors.append(RowError(0, 'Further row errors were omitted from this preview.'))
    return ParseResult(
        transactions=transactions,
        errors=errors,
        rejected_row_count=rejected_row_count,
    )


def _read_csv(statement: StatementImport) -> ParseResult:
    try:
        with statement.uploaded_file.open('rb') as binary_file:
            with io.TextIOWrapper(binary_file, encoding='utf-8-sig', newline='') as text_file:
                sample = text_file.read(8192)
                text_file.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
                except csv.Error:
                    dialect = csv.excel
                reader = csv.reader(text_file, dialect)
                rows = []
                for row_index, row in enumerate(reader):
                    if row_index >= MAX_ROWS + HEADER_SCAN_ROWS:
                        raise ParserError(f'The statement exceeds the {MAX_ROWS}-row limit.')
                    rows.append(tuple(row))
    except UnicodeDecodeError as error:
        raise ParserError('This CSV must be UTF-8 encoded.') from error
    except OSError as error:
        raise ParserError('The uploaded CSV could not be read.') from error
    return _parse_rows(rows)


def _read_xlsx(statement: StatementImport) -> ParseResult:
    try:
        with statement.uploaded_file.open('rb') as file_object:
            with zipfile.ZipFile(file_object) as workbook_archive:
                expanded_size = sum(info.file_size for info in workbook_archive.infolist())
                if expanded_size > MAX_EXPANDED_XLSX_BYTES:
                    raise ParserError('The Excel workbook expands beyond the safe processing limit.')
            file_object.seek(0)
            workbook = load_workbook(file_object, read_only=True, data_only=True)
            try:
                if not workbook.worksheets:
                    raise ParserError('The Excel workbook contains no worksheets.')
                worksheet = workbook.worksheets[0]
                rows = []
                for row_index, row in enumerate(worksheet.iter_rows(values_only=True)):
                    if row_index >= MAX_ROWS + HEADER_SCAN_ROWS:
                        raise ParserError(f'The statement exceeds the {MAX_ROWS}-row limit.')
                    rows.append(tuple(row))
            finally:
                workbook.close()
    except ParserError:
        raise
    except (InvalidFileException, OSError, ValueError, zipfile.BadZipFile) as error:
        raise ParserError('This Excel workbook could not be read safely.') from error
    return _parse_rows(rows)


def parse_tabular_statement(statement: StatementImport) -> ParseResult:
    file_format = PurePath(statement.original_filename).suffix.lower()
    if file_format == '.csv':
        return _read_csv(statement)
    if file_format == '.xlsx':
        return _read_xlsx(statement)
    raise ParserError('Only CSV and Excel (.xlsx) statements can be processed currently.')
