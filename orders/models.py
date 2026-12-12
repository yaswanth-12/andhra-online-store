import secrets
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from accounts.models import phone_validator
from locations.models import pin_validator


class Coupon(models.Model):
    """Coupons and offers: percentage, flat amount, or buy-X-get-Y (A3.7, B4.14)."""

    PERCENT = "percent"
    FLAT = "flat"
    BXGY = "bxgy"
    KIND_CHOICES = [(PERCENT, "Percentage off"), (FLAT, "Flat amount off"), (BXGY, "Buy X get Y free")]

    code = models.CharField(max_length=30, unique=True)
    description = models.CharField(max_length=200, blank=True)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    value = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, help_text="Percent or rupee amount. Not used for buy-X-get-Y."
    )
    max_discount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    buy_quantity = models.PositiveSmallIntegerField(default=0, help_text="Buy-X-get-Y: X.")
    get_quantity = models.PositiveSmallIntegerField(default=0, help_text="Buy-X-get-Y: Y.")
    products = models.ManyToManyField("catalog.Product", blank=True, help_text="Blank applies to all products.")
    categories = models.ManyToManyField("catalog.Category", blank=True)
    min_order_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True, help_text="Total uses. Blank = unlimited.")
    per_customer_limit = models.PositiveIntegerField(null=True, blank=True)
    is_active = models.BooleanField("Active", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)


class Cart(models.Model):
    """A cart belongs to a signed-in customer or to a guest session."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="cart")
    session_key = models.CharField(max_length=40, blank=True, db_index=True)
    coupon = models.ForeignKey(Coupon, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cart {self.pk} ({self.user or self.session_key})"


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["added_at"]
        constraints = [models.UniqueConstraint(fields=["cart", "variant"], name="unique_cart_variant")]


class OrderStatus(models.TextChoices):
    PLACED = "placed", "Placed"
    PAID = "paid", "Paid"
    CONFIRMED = "confirmed", "Confirmed"
    PACKED = "packed", "Packed"
    ASSIGNED = "assigned", "Assigned to Delivery"
    DISPATCHED = "dispatched", "Dispatched"
    DELIVERED = "delivered", "Delivered"
    FAILED = "failed", "Failed"
    RESCHEDULED = "rescheduled", "Rescheduled"
    CANCELLED = "cancelled", "Cancelled"
    RETURNED = "returned", "Returned"


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"
    EXPIRED = "expired", "Expired"
    REFUND_PENDING = "refund_pending", "Refund pending"
    REFUNDED = "refunded", "Refunded"
    PARTIALLY_REFUNDED = "partially_refunded", "Partially refunded"


class Priority(models.TextChoices):
    URGENT = "urgent", "Urgent"
    HIGH = "high", "High"
    NORMAL = "normal", "Normal"


def _order_number():
    return timezone.localtime().strftime("AOS%y%m%d") + "-" + secrets.token_hex(3).upper()


def _public_token():
    return secrets.token_urlsafe(24)


class Order(models.Model):
    number = models.CharField(max_length=20, unique=True, default=_order_number)
    checkout_key = models.CharField(
        max_length=64, unique=True, null=True, blank=True, editable=False,
        help_text="One-time key from the checkout page, so a double submit cannot create two orders.",
    )
    public_token = models.CharField(
        max_length=64, unique=True, default=_public_token, help_text="Lets a guest view their own order."
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")

    # Contact (guest details or account details at time of order)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=10, validators=[phone_validator])

    # Delivery address snapshot
    ship_name = models.CharField(max_length=150)
    ship_phone = models.CharField(max_length=10, validators=[phone_validator])
    ship_line1 = models.CharField(max_length=200)
    ship_line2 = models.CharField(max_length=200, blank=True)
    ship_landmark = models.CharField(max_length=120, blank=True)
    ship_city = models.CharField(max_length=60)
    ship_state = models.CharField(max_length=60)
    pincode = models.ForeignKey("locations.PinCode", on_delete=models.PROTECT, related_name="orders")
    selected_pincode = models.CharField(max_length=6, validators=[pin_validator], help_text="PIN chosen in the header.")
    pin_mismatch_confirmed = models.BooleanField(default=False)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    geocode_status = models.CharField(max_length=20, blank=True, help_text="Set by geocoding.")
    delivery_notes = models.TextField("Special instructions", blank=True)
    delivery_slot = models.ForeignKey("locations.DeliverySlot", null=True, blank=True, on_delete=models.SET_NULL)
    delivery_slot_label = models.CharField(max_length=80, blank=True)
    is_express = models.BooleanField(default=False)

    # Money
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    discount_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    delivery_charge = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    express_charge = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    gst_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    grand_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    prices_include_gst = models.BooleanField(default=True)
    coupon = models.ForeignKey(Coupon, null=True, blank=True, on_delete=models.SET_NULL)
    coupon_code = models.CharField(max_length=30, blank=True)
    payment_method_preference = models.CharField(max_length=20, blank=True)

    # Lifecycle
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.PLACED, db_index=True)
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, db_index=True)
    source_cart = models.ForeignKey("Cart", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                    help_text="Cart the order was placed from; emptied once payment is verified.")
    placed_at = models.DateTimeField(default=timezone.now)
    payment_expires_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, blank=True, db_index=True)
    due_date = models.DateField(null=True, blank=True)
    stock_deducted = models.BooleanField(default=False, help_text="Guards against double-counting stock.")
    stock_restored = models.BooleanField(default=False)

    # Review flags (payment mismatches, inactive PIN, address accuracy)
    needs_review = models.BooleanField(default=False, db_index=True)
    review_reason = models.TextField(blank=True)

    # Delivery (Part B)
    assigned_staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_orders"
    )
    courier_name = models.CharField(max_length=80, blank=True)
    courier_tracking = models.CharField(max_length=80, blank=True)
    delivery_outcome_reason = models.TextField(blank=True)

    geocode_distance_km = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    geocoded_pincode = models.CharField(max_length=6, blank=True)
    location_source = models.CharField(
        max_length=20, blank=True,
        choices=[("customer", "Customer's map pin"), ("geocoder", "Looked up from the address"), ("staff", "Set by staff")],
        help_text="Where the delivery map position came from.")
    location_corrected = models.BooleanField(default=False, help_text="Pin position set by hand.")

    invoice_number = models.CharField(max_length=30, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-placed_at"]
        permissions = [
            ("view_dashboard", "Can view the back-office dashboard"),
            ("manage_orders", "Can update order status, assign and print"),
            ("refund_order", "Can refund orders through the gateway"),
            ("plan_routes", "Can use the order map and plan routes"),
            ("deliver_orders", "Can see assigned deliveries and update them"),
            ("view_reports", "Can view reports"),
            ("export_orders", "Can export order data"),
        ]

    def __str__(self):
        return self.number

    def get_absolute_url(self):
        return reverse("orders:detail", args=[self.number, self.public_token])

    @property
    def is_payment_open(self):
        return (
            self.status == OrderStatus.PLACED
            and self.payment_status in (PaymentStatus.PENDING, PaymentStatus.FAILED, PaymentStatus.EXPIRED)
        )

    @property
    def is_payment_expired(self):
        return self.payment_status == PaymentStatus.EXPIRED or (
            self.payment_status in (PaymentStatus.PENDING, PaymentStatus.FAILED)
            and self.payment_expires_at is not None
            and self.payment_expires_at < timezone.now()
        )

    @property
    def address_one_line(self):
        parts = [self.ship_line1, self.ship_line2, self.ship_landmark, self.ship_city, self.ship_state, self.pincode.code]
        return ", ".join(p for p in parts if p)

    @property
    def total_weight_grams(self):
        return sum(i.weight_grams * i.quantity for i in self.items.all())

    @property
    def is_perishable(self):
        return any(i.is_perishable for i in self.items.all())


class OrderItem(models.Model):
    """Line item snapshot with per-line GST (C1)."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey("catalog.Variant", null=True, on_delete=models.SET_NULL)
    product_name = models.CharField(max_length=150)
    variant_label = models.CharField(max_length=60)
    sku = models.CharField(max_length=40)
    weight_grams = models.PositiveIntegerField(default=0)
    is_perishable = models.BooleanField(default=False)
    hsn_code = models.CharField(max_length=10, blank=True)
    quantity = models.PositiveIntegerField()
    free_quantity = models.PositiveIntegerField(default=0, help_text="Units free under a buy-X-get-Y offer.")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2)
    taxable_value = models.DecimalField(max_digits=12, decimal_places=2)
    gst_amount = models.DecimalField(max_digits=12, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.product_name} {self.variant_label} x {self.quantity}"

    @property
    def cgst(self):
        return (self.gst_amount / 2).quantize(Decimal("0.01"))

    @property
    def sgst(self):
        return self.gst_amount - self.cgst


class OrderStatusHistory(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    note = models.TextField(blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    actor = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name_plural = "order status history"

    @property
    def to_label(self):
        return OrderStatus(self.to_status).label if self.to_status in OrderStatus.values else self.to_status


class PaymentAttempt(models.Model):
    """One trip to the gateway. Card data never touches our servers (A3.8)."""

    CREATED = "created"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STATUS_CHOICES = [(CREATED, "Created"), (SUCCESS, "Success"), (FAILED, "Failed"), (CANCELLED, "Cancelled")]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    gateway = models.CharField(max_length=20)
    gateway_order_id = models.CharField(max_length=80, unique=True)
    gateway_payment_id = models.CharField(max_length=80, blank=True)
    amount_paise = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="INR")
    method = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=CREATED)
    error_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class WebhookEvent(models.Model):
    """Every gateway webhook received, stored for idempotency and review."""

    gateway = models.CharField(max_length=20)
    event_id = models.CharField(max_length=120, blank=True, db_index=True)
    event_type = models.CharField(max_length=60)
    signature_valid = models.BooleanField(default=False)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    result = models.CharField(max_length=255, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at"]


class CustomerRequest(models.Model):
    """Cancellation or return requested by the customer within the window (A3.9)."""

    CANCEL = "cancel"
    RETURN = "return"
    KIND_CHOICES = [(CANCEL, "Cancellation"), (RETURN, "Return")]
    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"
    STATUS_CHOICES = [(OPEN, "Open"), (APPROVED, "Approved"), (REJECTED, "Rejected")]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="requests")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} for {self.order}"


class Refund(models.Model):
    """Refund through the payment gateway (B2, B4.7)."""

    PENDING = "pending"
    PROCESSED = "processed"
    FAILED = "failed"
    STATUS_CHOICES = [(PENDING, "Pending"), (PROCESSED, "Processed"), (FAILED, "Failed")]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="refunds")
    payment = models.ForeignKey(PaymentAttempt, null=True, on_delete=models.SET_NULL)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    gateway_refund_id = models.CharField(max_length=80, blank=True)
    error = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Refund {self.amount} for {self.order}"
