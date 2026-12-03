import zipfile
from pathlib import PurePath

from django import forms
from django.conf import settings

from .models import StatementImport


class StatementUploadForm(forms.Form):
    institution = forms.ChoiceField(
        label='Where is this statement from?',
        choices=StatementImport.Institution.choices,
    )
    statement_file = forms.FileField(
        label='Choose a statement file',
        widget=forms.ClearableFileInput(attrs={
            'accept': '.csv,.pdf,.xlsx',
        }),
    )

    def clean_statement_file(self):
        uploaded_file = self.cleaned_data['statement_file']
        filename = PurePath(uploaded_file.name).name
        extension = PurePath(filename).suffix.lower()
        allowed_extensions = {'.csv', '.pdf', '.xlsx'}

        if extension not in allowed_extensions:
            raise forms.ValidationError(
                'Choose a CSV, PDF, or Excel (.xlsx) statement.'
            )
        if len(filename) > 255:
            raise forms.ValidationError('The filename must be 255 characters or fewer.')
        if uploaded_file.size == 0:
            raise forms.ValidationError('The selected file is empty.')
        if uploaded_file.size > settings.MAX_STATEMENT_UPLOAD_BYTES:
            max_size_mb = settings.MAX_STATEMENT_UPLOAD_BYTES // (1024 * 1024)
            raise forms.ValidationError(
                f'Choose a file smaller than {max_size_mb} MB.'
            )

        if extension == '.csv':
            uploaded_file.seek(0)
            content = uploaded_file.read()
            uploaded_file.seek(0)
            self._validate_csv(content)
        elif extension == '.pdf':
            uploaded_file.seek(0)
            sample = uploaded_file.read(4096)
            uploaded_file.seek(0)
            if not sample.lstrip().startswith(b'%PDF-'):
                raise forms.ValidationError('This file does not look like a PDF statement.')
        else:
            self._validate_xlsx(uploaded_file)

        return uploaded_file

    @staticmethod
    def _validate_csv(sample):
        if not sample.strip():
            raise forms.ValidationError('This CSV file has no readable statement data.')
        if b'\x00' in sample:
            raise forms.ValidationError('This CSV file contains invalid binary data.')
        try:
            sample.decode('utf-8-sig')
        except UnicodeDecodeError as error:
            raise forms.ValidationError(
                'This CSV file must use UTF-8 text encoding.'
            ) from error

    @staticmethod
    def _validate_xlsx(uploaded_file):
        try:
            with zipfile.ZipFile(uploaded_file) as workbook:
                members = set(workbook.namelist())
        except (zipfile.BadZipFile, OSError) as error:
            raise forms.ValidationError(
                'This file does not look like an Excel workbook.'
            ) from error
        finally:
            uploaded_file.seek(0)

        if '[Content_Types].xml' not in members or 'xl/workbook.xml' not in members:
            raise forms.ValidationError(
                'This file does not contain a valid Excel workbook.'
            )
