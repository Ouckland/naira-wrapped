# Guest statement imports

## Current scope

Guests can upload CSV and Excel (`.xlsx`) exports without creating an account.
PDFs are not parsed. The generic parser looks for a header row in the first 20
rows and requires a transaction date, description, and either an amount column
or both debit and credit columns. It accepts common header aliases, ISO or
day-first dates, and NGN by default when no currency column is present.
The `--` placeholder in an unused debit or credit column is treated as empty.

The parser limits imports to 50,000 rows and 100 columns. Excel workbooks are
also limited to 100 MB when expanded. It previews valid rows and records
individual row errors; it does not treat provider-specific OPay or PalmPay
layouts as verified.

## Review and deduplication

Import statuses are `uploaded`, `processing`, `preview`, `imported`, and
`failed`. The standard guest upload flow parses the statement and automatically
confirms valid, non-duplicate rows before opening the financial snapshot.
Unparseable rows are skipped and reported with a link to review the import.
If no valid transactions can be read, the import details show the parser errors
instead of opening an empty success state. Rows matching a reference,
transaction date, amount, direction, and currency in an earlier confirmed
import from the same guest and institution are treated as likely duplicates
and excluded. Rows without references are never automatically marked as
duplicates.

## Categorization and corrections

Imported descriptions receive conservative keyword-based category suggestions.
Unmatched descriptions stay uncategorized. Guests can change a category and set
an optional display description while reviewing or after confirmation. The
original description, amount, and date remain unchanged; category corrections
are marked as manual and are scoped to the guest session that owns the import.

## Financial snapshots

The guest insights page aggregates only confirmed, non-duplicate transactions
from unexpired imports in the same browser session. Amounts are never combined
across currencies. Credits and debits categorized as transfers are reported
separately and excluded from net flow, spending totals, and monthly trends.
Unrecognized transfers can still appear in other categories; the page explains
this limitation. The monthly chart covers the 12 calendar months ending at the
latest non-transfer activity for each currency.

## Wrapped stories

The private `/wrapped/` story is generated on request for a selected calendar
year and currency. It uses confirmed, non-duplicate transactions from
unexpired imports in the same browser session; no generated story is stored.
Coverage dates show the first and last included transactions and do not imply
that every account or day is represented.

Money in, spending, and net recorded flow exclude transactions categorized as
Transfers; transfer-in and transfer-out are shown separately without netting
across accounts. The top-category share is calculated from categorized,
non-transfer spending. The peak month excludes categorized transfers, while
activity counts include them. Unrecognized transfers may remain in spending.
The optional ambient score is generated in the browser, starts only on user
request, and pauses when the page is hidden.

Deleting an import deletes its private upload and all associated transactions.
Uploads expire 30 days after receipt by default; `STATEMENT_RETENTION_DAYS`
can change this duration to a positive number of days.

## Expiry cleanup

The cleanup command deletes expired upload files and database records:

```powershell
python manage.py purge_expired_statements
```

The command is safe to run repeatedly. Deployment environments should schedule
it to run daily; this repository does not configure a host-specific scheduler.
