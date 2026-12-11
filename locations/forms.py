from django import forms

from .models import NotifySignup, pin_validator

CONSENT_TEXT = (
    "I agree to receive an email when delivery starts in this PIN code. "
    "I can unsubscribe at any time using the link in that email."
)


class PinForm(forms.Form):
    pincode = forms.CharField(
        max_length=6, min_length=6, validators=[pin_validator],
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "postal-code", "placeholder": "6-digit PIN code", "pattern": "[1-9][0-9]{5}"}),
    )


class NotifyForm(forms.ModelForm):
    consent = forms.BooleanField(required=True, label=CONSENT_TEXT)

    class Meta:
        model = NotifySignup
        fields = ["pincode", "email", "phone", "consent"]
        widgets = {
            "pincode": forms.HiddenInput(),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com"}),
            "phone": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel", "placeholder": "Optional"}),
        }
        labels = {"phone": "Phone (optional)"}

    def validate_unique(self):
        # Duplicates are handled in the view with a friendly message.
        pass
