from django import forms
from django.contrib.auth import password_validation

from locations.models import pin_validator

from .models import Address, User, normalize_phone, phone_validator


class IdentifierForm(forms.Form):
    identifier = forms.CharField(
        label="Email or mobile number", max_length=254,
        widget=forms.TextInput(attrs={"autocomplete": "username", "placeholder": "you@example.com or 98XXXXXXXX"}),
    )

    def clean_identifier(self):
        v = self.cleaned_data["identifier"].strip()
        if "@" in v:
            forms.EmailField().clean(v)
            return v.lower()
        p = normalize_phone(v)
        phone_validator(p)
        return p


class PasswordLoginForm(IdentifierForm):
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class OTPForm(forms.Form):
    code = forms.CharField(
        label="6-digit code", min_length=6, max_length=6,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "pattern": "[0-9]{6}"}),
    )


class RegisterForm(forms.Form):
    full_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(label="Mobile number", max_length=13, widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}))
    password = forms.CharField(
        required=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Optional. You can always sign in with a one-time code instead.",
    )

    def clean_email(self):
        e = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=e).exists():
            raise forms.ValidationError("An account with this email already exists. Please sign in.")
        return e

    def clean_phone(self):
        p = normalize_phone(self.cleaned_data["phone"])
        phone_validator(p)
        if User.objects.filter(phone=p).exists():
            raise forms.ValidationError("An account with this mobile number already exists. Please sign in.")
        return p

    def clean_password(self):
        pw = self.cleaned_data.get("password")
        if pw:
            password_validation.validate_password(pw)
        return pw


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email", "phone", "preferred_pincode"]
        labels = {"preferred_pincode": "Default PIN code", "phone": "Mobile number"}

    def clean_phone(self):
        p = self.cleaned_data.get("phone")
        if not p:
            return None
        p = normalize_phone(p)
        phone_validator(p)
        if User.objects.filter(phone=p).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This mobile number is used by another account.")
        return p

    def clean_email(self):
        e = (self.cleaned_data.get("email") or "").lower() or None
        if e and User.objects.filter(email__iexact=e).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This email is used by another account.")
        return e

    def clean(self):
        data = super().clean()
        if not data.get("email") and not data.get("phone"):
            raise forms.ValidationError("Keep at least an email or a mobile number on your account.")
        return data


class AddressForm(forms.ModelForm):
    class Meta:
        model = Address
        fields = ["label", "full_name", "phone", "line1", "line2", "landmark", "city", "state", "pincode", "is_default",
                  "latitude", "longitude"]
        widgets = {"state": forms.Select(choices=[("Telangana", "Telangana"), ("Andhra Pradesh", "Andhra Pradesh")]),
                   "latitude": forms.HiddenInput, "longitude": forms.HiddenInput}
        labels = {"is_default": "Make this my default address", "phone": "Mobile number", "pincode": "PIN code"}

    def clean_phone(self):
        p = normalize_phone(self.cleaned_data["phone"])
        phone_validator(p)
        return p

    def clean(self):
        data = super().clean()
        from logistics.geo import in_india

        if (data.get("latitude") is None) != (data.get("longitude") is None) or (
                data.get("latitude") is not None and not in_india(data["latitude"], data["longitude"])):
            data["latitude"] = data["longitude"] = None  # ignore a half or out-of-range pin; the address still saves
        return data

    def clean_pincode(self):
        p = self.cleaned_data["pincode"].strip()
        pin_validator(p)
        return p
