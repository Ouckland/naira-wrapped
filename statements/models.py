import uuid
from datetime import timedelta

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils import timezone
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateStatementStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(
            location=settings.PRIVATE_UPLOAD_ROOT,
            base_url='/_private-statement-files/',
            file_permissions_mode=0o600,
            directory_permissions_mode=0o700,
        )

    def url(self, name):
        raise ValueError('Uploaded statements do not have public URLs.')


def statement_upload_path(instance, filename):
    extension = filename.rsplit('.', 1)[-1].lower()
    return f'statement-imports/{instance.pk}.{extension}'


def statement_expiry():
    return timezone.now() + timedelta(days=settings.STATEMENT_RETENTION_DAYS)


class StatementImport(models.Model):
    class Institution(models.TextChoices):
        OPAY = 'opay', 'OPay'
        PALMPAY = 'palmpay', 'PalmPay'

    class Status(models.TextChoices):
        UPLOADED = 'uploaded', 'Uploaded'
        PROCESSING = 'processing', 'Processing'
        PREVIEW = 'preview', 'Ready to review'
        IMPORTED = 'imported', 'Imported'
        FAILED = 'failed', 'Needs attention'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    guest_session_hash = models.CharField(max_length=64, db_index=True)
    institution = models.CharField(max_length=20, choices=Institution.choices)
    original_filename = models.CharField(max_length=255)
    file_format = models.CharField(max_length=10)
    uploaded_file = models.FileField(
        upload_to=statement_upload_path,
        storage=PrivateStatementStorage(),
    )
    size_bytes = models.PositiveBigIntegerField()
    parsed_transaction_count = models.PositiveIntegerField(default=0)
    imported_transaction_count = models.PositiveIntegerField(default=0)
    rejected_row_count = models.PositiveIntegerField(default=0)
    validation_errors = models.JSONField(default=list, blank=True)
    processing_error = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UPLOADED,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(default=statement_expiry, db_index=True)

    class Meta:
        ordering = ('-uploaded_at',)

    def __str__(self):
        return f'{self.get_institution_display()} statement ({self.uploaded_at:%Y-%m-%d})'
