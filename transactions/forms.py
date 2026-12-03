from django import forms

from .models import Transaction


class TransactionCorrectionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = ('category', 'display_description')
        widgets = {
            'display_description': forms.TextInput(attrs={
                'maxlength': 500,
                'placeholder': 'Keep bank description',
            }),
        }
