from django.core.management.base import BaseCommand
from django.utils import timezone

from statements.models import StatementImport


class Command(BaseCommand):
    help = 'Permanently delete expired guest statement imports and their uploaded files.'

    def handle(self, *args, **options):
        expired = StatementImport.objects.filter(
            expires_at__lte=timezone.now(),
        )
        deleted_count = 0

        while True:
            expired_ids = list(expired.values_list('pk', flat=True)[:500])
            if not expired_ids:
                break
            for statement_id in expired_ids:
                statement = StatementImport.objects.filter(pk=statement_id).first()
                if statement is None:
                    continue
                statement.uploaded_file.delete(save=False)
                statement.delete()
                deleted_count += 1

        self.stdout.write(
            self.style.SUCCESS(f'Deleted {deleted_count} expired statement import(s).')
        )
