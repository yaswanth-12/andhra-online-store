from django import forms

from accounts.models import normalize_phone, phone_validator
from locations.models import DeliverySlot, pin_validator
from logistics.geo import in_india

from .payments import METHODS

STATES = [("Telangana", "Telangana"), ("Andhra Pradesh", "Andhra Pradesh")]


class CheckoutForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(label="Mobile number", max_length=13, widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}))

    saved_address = forms.ChoiceField(required=False, widget=forms.RadioSelect)
    full_name = forms.CharField(label="Recipient name", max_length=150, required=False, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    ship_phone = forms.CharField(label="Recipient mobile", max_length=13, required=False, widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}))
    line1 = forms.CharField(label="House / flat, building", max_length=200, required=False, widget=forms.TextInput(attrs={"autocomplete": "address-line1"}))
    line2 = forms.CharField(label="Street, area", max_length=200, required=False, widget=forms.TextInput(attrs={"autocomplete": "address-line2"}))
    landmark = forms.CharField(max_length=120, required=False)
    city = forms.CharField(max_length=60, required=False, widget=forms.TextInput(attrs={"autocomplete": "address-level2"}))
    state = forms.ChoiceField(choices=STATES, required=False)
    pincode = forms.CharField(label="PIN code", max_length=6, required=False, widget=forms.TextInput(attrs={"autocomplete": "postal-code", "inputmode": "numeric"}))
    address_mode = forms.ChoiceField(choices=[("type", "Type my full address"), ("location", "Use my current location")],
                                     required=False, initial="type", widget=forms.RadioSelect)
    latitude = forms.DecimalField(required=False, max_digits=9, decimal_places=6, widget=forms.HiddenInput)
    longitude = forms.DecimalField(required=False, max_digits=9, decimal_places=6, widget=forms.HiddenInput)
    save_address = forms.BooleanField(required=False, initial=True, label="Save this address to my account")

    confirm_pin_mismatch = forms.BooleanField(required=False)
    slot = forms.ModelChoiceField(queryset=DeliverySlot.objects.none(), required=False, widget=forms.RadioSelect, empty_label=None)
    express = forms.BooleanField(required=False)
    notes = forms.CharField(label="Delivery instructions", required=False, max_length=500, widget=forms.Textarea(attrs={"rows": 2}))
    payment_method = forms.ChoiceField(choices=METHODS, widget=forms.RadioSelect, initial="upi")
    accept_terms = forms.BooleanField(required=True, label="I agree to the terms of use and privacy policy")

    def __init__(self, *args, user=None, slots=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.addresses = list(user.addresses.all()) if user and user.is_authenticated else []
        if self.addresses:
            self.fields["saved_address"].choices = [(str(a.pk), str(a)) for a in self.addresses] + [("new", "Use a new address")]
        else:
            del self.fields["saved_address"]
        if not (user and user.is_authenticated):
            del self.fields["save_address"]
        for f in ("full_name", "ship_phone", "line1", "city", "state", "pincode"):
            self.fields[f].widget.attrs["aria-required"] = "true"
        if slots is not None:
            self.fields["slot"].queryset = slots

    def clean_phone(self):
        p = normalize_phone(self.cleaned_data["phone"])
        phone_validator(p)
        return p

    def clean(self):
        data = super().clean()
        choice = data.get("saved_address") or "new"
        if choice != "new":
            addr = next((a for a in self.addresses if str(a.pk) == choice), None)
            if addr is None:
                self.add_error("saved_address", "Choose one of your saved addresses.")
                return data
            data["address"] = {
                "full_name": addr.full_name, "phone": addr.phone, "line1": addr.line1, "line2": addr.line2,
                "landmark": addr.landmark, "city": addr.city, "state": addr.state, "pincode": addr.pincode,
                "latitude": addr.latitude, "longitude": addr.longitude,
            }
            return data
        for f in ("full_name", "ship_phone", "line1", "city", "state", "pincode"):
            if not data.get(f):
                self.add_error(f, "This field is required.")
        if data.get("ship_phone"):
            p = normalize_phone(data["ship_phone"])
            try:
                phone_validator(p)
                data["ship_phone"] = p
            except forms.ValidationError as e:
                self.add_error("ship_phone", e)
        if data.get("pincode"):
            try:
                pin_validator(data["pincode"])
            except forms.ValidationError as e:
                self.add_error("pincode", e)
        if not self.errors:
            data["address"] = {
                "full_name": data["full_name"], "phone": data["ship_phone"], "line1": data["line1"], "line2": data.get("line2", ""),
                "landmark": data.get("landmark", ""), "city": data["city"], "state": data["state"], "pincode": data["pincode"],
            }
            lat, lng = data.get("latitude"), data.get("longitude")
            if data.get("address_mode") == "location":
                if lat is not None and lng is not None and in_india(lat, lng):
                    data["address"].update(latitude=lat, longitude=lng)  # the customer's own map pin
                else:
                    self.add_error("latitude", "Share your location or drop the pin on the map, or choose Type my full address.")
                    del data["address"]
        return data


class CustomerRequestForm(forms.Form):
    kind = forms.ChoiceField(choices=[("cancel", "Cancel"), ("return", "Return")], widget=forms.HiddenInput)
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=1000)
