# Guest statement imports

## Current scope

Guests can upload CSV and Excel (`.xlsx`) exports without creating an account.
PDFs are not parsed. The generic parser looks for a header row in the first 20
rows and requires a transaction date, description, and either an amount column
or both debit and credit columns. It accepts common header aliases, ISO or
day-first dates, and NGN by default when no currency column is present.

The parser limits imports to 50,000 rows and 100 columns. Excel workbooks are
also limited to 100 MB when expanded. It previews valid rows and records
individual row errors; it does not treat provider-specific OPay or PalmPay
layouts as verified.

## Review and deduplication

Import statuses are `uploaded`, `processing`, `preview`, `imported`, and
`failed`. Parsing creates unconfirmed transaction rows. The guest must confirm
the preview before the rows become imported data. Rows with a matching
reference, transaction date, amount, direction, and currency in an earlier
confirmed import from the same guest and institution are marked as likely
duplicates and excluded from confirmation. Rows without references are never
automatically marked as duplicates.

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
