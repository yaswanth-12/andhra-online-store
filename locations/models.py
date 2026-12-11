import secrets

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

pin_validator = RegexValidator(r"^[1-9][0-9]{5}$", "Enter a valid 6-digit PIN code.")


class PinGroup(models.Model):
    """Region group of PIN codes, used for group-level availability and pricing (B4.2, B4.3, B4.5)."""

    name = models.CharField(max_length=100, unique=True)
    city = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class PinCode(models.Model):
    """The PIN code register (B4.2, C2)."""

    ACTIVE = "active"
    COMING_SOON = "coming_soon"
    INACTIVE = "inactive"
    STATUS_CHOICES = [(ACTIVE, "Active"), (COMING_SOON, "Coming Soon"), (INACTIVE, "Inactive")]

    OWN_STAFF = "own_staff"
    COURIER = "courier"
    METHOD_CHOICES = [(OWN_STAFF, "Own delivery staff"), (COURIER, "Courier partner")]

    code = models.CharField(max_length=6, unique=True, validators=[pin_validator])
    city = models.CharField(max_length=60)
    area_name = models.CharField(max_length=120)
    group = models.ForeignKey(PinGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="pincodes")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=COMING_SOON, db_index=True)

    delivery_charge = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    free_delivery_threshold = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, help_text="Order subtotal for free delivery. Blank = never free."
    )
    estimated_delivery_days = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Working days. Blank uses the store-wide delivery promise."
    )
    same_day_cutoff = models.TimeField(null=True, blank=True, help_text="Blank uses the store-wide cut-off.")
    delivery_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default=OWN_STAFF)
    offers_slots = models.BooleanField(default=False)

    centroid_lat = models.DecimalField("Map centre latitude", max_digits=9, decimal_places=6, null=True, blank=True)
    centroid_lng = models.DecimalField("Map centre longitude", max_digits=9, decimal_places=6, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["city", "code"]
        verbose_name = "PIN code"

    def __str__(self):
        return f"{self.code} {self.area_name}, {self.city}"

    @property
    def is_active(self):
        return self.status == self.ACTIVE

    def promise_days(self):
        from core.models import SiteSettings

        return self.estimated_delivery_days or SiteSettings.get().delivery_promise_days

    def cutoff(self):
        from core.models import SiteSettings

        return self.same_day_cutoff or SiteSettings.get().default_same_day_cutoff

    def delivery_charge_for(self, subtotal):
        if self.free_delivery_threshold is not None and subtotal >= self.free_delivery_threshold:
            return 0
        return self.delivery_charge


class DeliverySlot(models.Model):
    pincode = models.ForeignKey(PinCode, on_delete=models.CASCADE, related_name="slots")
    label = models.CharField(max_length=60, help_text='For example "Morning 9 AM - 12 PM".')
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_active = models.BooleanField("Active", default=True)

    class Meta:
        ordering = ["start_time"]

    def __str__(self):
        return f"{self.label} ({self.pincode.code})"


def _token():
    return secrets.token_urlsafe(24)


class NotifySignup(models.Model):
    """"Notify me when delivery starts" sign-ups (A3.3, C2).

    The PIN code is stored as text so that sign-ups for PIN codes not yet in the
    register still count toward demand reports.
    """

    pincode = models.CharField(max_length=6, validators=[pin_validator], db_index=True)
    email = models.EmailField()
    phone = models.CharField(max_length=15, blank=True)
    consent = models.BooleanField(default=False)
    consent_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    unsubscribe_token = models.CharField(max_length=64, unique=True, default=_token)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["email", "pincode"], name="unique_notify_email_pin"),
        ]

    def __str__(self):
        return f"{self.email} for {self.pincode}"

    @property
    def is_subscribed(self):
        return self.consent and self.unsubscribed_at is None

    def unsubscribe_url(self):
        from django.urls import reverse

        return settings.SITE_URL + reverse("locations:unsubscribe", args=[self.unsubscribe_token])


class PinHistory(models.Model):
    """Every PIN code a session or customer selects, for analytics (C2)."""

    pincode = models.CharField(max_length=6, db_index=True)
    session_key = models.CharField(max_length=40, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    status_at_time = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "PIN history"
