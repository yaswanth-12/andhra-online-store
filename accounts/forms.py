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
    """Sign up: name, a password, and either an email or a mobile number (the customer chooses).
    The confirmation code goes to the one they chose."""

    full_name = forms.CharField(label="Full name", max_length=150, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    method = forms.ChoiceField(
        label="Sign up with", choices=[("email", "Email"), ("phone", "Mobile number")], initial="email",
        widget=forms.RadioSelect,
    )
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com"}))
    phone = forms.CharField(label="Mobile number", max_length=13, required=False,
                            widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel", "placeholder": "10-digit mobile number"}))
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="At least 8 characters. Avoid common words and only numbers.",
    )

    def clean_full_name(self):
        name = self.cleaned_data["full_name"].strip()
        if not name:
            raise forms.ValidationError("Please enter your name.")
        return name

    def clean_password(self):
        pw = self.cleaned_data.get("password")
        password_validation.validate_password(pw)
        return pw

    def clean(self):
        data = super().clean()
        method = data.get("method") or "email"
        if method == "email":
            e = (data.get("email") or "").lower()
            if not e:
                self.add_error("email", "Enter your email, or choose Mobile number.")
            elif User.objects.filter(email__iexact=e).exists():
                self.add_error("email", "An account with this email already exists. Please sign in.")
            data["email"], data["phone"] = e or None, None
        else:
            raw = (data.get("phone") or "").strip()
            if not raw:
                self.add_error("phone", "Enter your mobile number, or choose Email.")
            else:
                p = normalize_phone(raw)
                try:
                    phone_validator(p)
                except forms.ValidationError as exc:
                    self.add_error("phone", exc)
                else:
                    if User.objects.filter(phone=p).exists():
                        self.add_error("phone", "An account with this mobile number already exists. Please sign in.")
                data["phone"] = p
            data["email"] = None
        data["identifier"] = data.get("email") if method == "email" else data.get("phone")
        return data


class ProfileForm(forms.ModelForm):
    """Name and delivery area. Email and mobile number are changed separately, with a code (ContactChangeForm)."""

    class Meta:
        model = User
        fields = ["full_name", "preferred_pincode"]
        labels = {"full_name": "Full name", "preferred_pincode": "Default PIN code"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["full_name"].required = True
        self.fields["full_name"].error_messages["required"] = "Please enter your name."
        self.fields["preferred_pincode"].widget.attrs["data-hide-optional"] = "1"
        self.fields["preferred_pincode"].help_text = "Used to show prices and delivery for your area."

    def clean_full_name(self):
        name = (self.cleaned_data.get("full_name") or "").strip()
        if not name:
            raise forms.ValidationError("Please enter your name.")
        return name


class ContactChangeForm(forms.Form):
    """A new email or mobile number for this account. It only takes effect after the code sent to it is entered."""

    value = forms.CharField(max_length=254)

    def __init__(self, *args, kind, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind, self.user = kind, user
        if kind == "email":
            self.fields["value"] = forms.EmailField(label="New email address", widget=forms.EmailInput(attrs={"autocomplete": "email"}))
        else:
            self.fields["value"] = forms.CharField(label="New mobile number", max_length=13,
                                                   widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}))

    def clean_value(self):
        v = self.cleaned_data["value"].strip()
        if self.kind == "email":
            v = v.lower()
            if self.user.email and v == self.user.email.lower():
                raise forms.ValidationError("That is already your email.")
            if User.objects.filter(email__iexact=v).exclude(pk=self.user.pk).exists():
                raise forms.ValidationError("This email belongs to another account.")
        else:
            v = normalize_phone(v)
            phone_validator(v)
            if v == self.user.phone:
                raise forms.ValidationError("That is already your mobile number.")
            if User.objects.filter(phone=v).exclude(pk=self.user.pk).exists():
                raise forms.ValidationError("This mobile number belongs to another account.")
        return v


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
