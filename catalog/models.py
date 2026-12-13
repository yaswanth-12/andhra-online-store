from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.validators import IMAGE_VALIDATORS
from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import timezone


class Category(models.Model):
    """Product category. GST rate and default perishability are set per category (B4.4, B4.8)."""

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    gst_rate = models.DecimalField(
        "GST rate %", max_digits=5, decimal_places=2, default=Decimal("5.00"), validators=[MinValueValidator(0)]
    )
    hsn_code = models.CharField("HSN code", max_length=10, blank=True, help_text="Printed on GST invoices.")
    is_perishable_default = models.BooleanField("Perishable by default", default=False)
    image = models.ImageField(upload_to="categories/", blank=True, validators=IMAGE_VALIDATORS)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("catalog:list") + f"?category={self.slug}"


class DietaryTag(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SpiceLevel(models.IntegerChoices):
    NONE = 0, "Not spicy"
    MILD = 1, "Mild"
    MEDIUM = 2, "Medium"
    HOT = 3, "Hot"
    EXTRA_HOT = 4, "Extra hot"


class ProductQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(is_visible=True, is_deleted=False)


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=160, unique=True)
    short_description = models.CharField(max_length=255, blank=True)
    search_terms = models.CharField(
        "Other names and spellings", max_length=300, blank=True,
        help_text="Comma-separated words customers might search for, such as other spellings, English or Telugu names. "
        "For example: putharekulu, paper sweet.")
    description = models.TextField(blank=True)
    ingredients = models.TextField(blank=True)
    allergens = models.CharField(max_length=255, blank=True, help_text="For example: peanuts, sesame, gluten.")
    shelf_life = models.CharField(max_length=80, blank=True, help_text='For example "3 months from manufacture".')
    storage_instructions = models.TextField(blank=True)
    spice_level = models.PositiveSmallIntegerField(choices=SpiceLevel.choices, default=SpiceLevel.NONE)
    dietary_tags = models.ManyToManyField(DietaryTag, blank=True, related_name="products")
    is_perishable = models.BooleanField(
        "Perishable", null=True, blank=True, help_text="Blank uses the category default."
    )
    is_vegetarian = models.BooleanField("Vegetarian", default=True)
    available_everywhere = models.BooleanField(
        default=True,
        help_text="Available in every active PIN code unless switched off on the Availability page. "
        "Turn off to sell only where switched on.",
    )
    is_visible = models.BooleanField("Visible", default=True, help_text="Hidden products do not appear in the store.")
    is_deleted = models.BooleanField("Deleted", default=False)
    is_featured = models.BooleanField("Featured", default=False)
    related_products = models.ManyToManyField("self", blank=True, symmetrical=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["category__sort_order", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("catalog:detail", args=[self.slug])

    @property
    def perishable(self):
        return self.category.is_perishable_default if self.is_perishable is None else self.is_perishable

    @property
    def gst_rate(self):
        return self.category.gst_rate

    @property
    def primary_image(self):
        imgs = list(self.images.all())
        return imgs[0] if imgs else None

    @property
    def average_rating(self):
        approved = [r.rating for r in self.reviews.all() if r.is_approved]
        return round(sum(approved) / len(approved), 1) if approved else None


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="products/", blank=True, validators=IMAGE_VALIDATORS)
    image_url = models.CharField(
        max_length=300, blank=True, help_text="URL or static path, used when no file is uploaded (for example, seed data)."
    )
    alt_text = models.CharField(max_length=200)
    is_lifestyle = models.BooleanField("Lifestyle photo", default=False, help_text="A photo of the product in use, such as a served dish. Aim for at least one per product.")
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.alt_text

    @property
    def src(self):
        if self.image:
            return self.image.url
        if self.image_url and not self.image_url.startswith(("http://", "https://", "/")):
            from django.templatetags.static import static

            return static(self.image_url)
        return self.image_url


class Variant(models.Model):
    """A sellable pack size of a product, for example 250 g or 500 g."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    label = models.CharField(max_length=60, help_text='Pack size label, for example "250 g".')
    weight_grams = models.PositiveIntegerField(help_text="Net weight in grams, used for route weight totals.")
    sku = models.CharField(max_length=40, unique=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, help_text="Default company price.")
    mrp = models.DecimalField(
        "MRP", max_digits=10, decimal_places=2, null=True, blank=True, help_text="Optional; shows a discount when higher than the price."
    )
    spice_level = models.PositiveSmallIntegerField(
        choices=SpiceLevel.choices, null=True, blank=True, help_text="Blank uses the product's spice level."
    )
    is_active = models.BooleanField("Active", default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "weight_grams"]

    def __str__(self):
        return f"{self.product.name} - {self.label}"

    @property
    def effective_spice_level(self):
        return self.product.spice_level if self.spice_level is None else self.spice_level

    def sellable_stock(self, location=None):
        """Quantity in non-expired batches (expired stock is never sold, B4.6)."""
        today = timezone.localdate()
        qs = self.batches.filter(Q(best_before__isnull=True) | Q(best_before__gte=today), quantity__gt=0)
        if location is not None:
            qs = qs.filter(location=location)
        return qs.aggregate(total=Sum("quantity"))["total"] or 0


class ProductAvailability(models.Model):
    """One cell of the availability matrix: a product (optionally one pack size) against
    a PIN code or PIN group, with an optional PIN-specific price (B4.2, B4.3, B4.5, C2).

    Precedence: PIN code rule over PIN group rule; pack-size rule over whole-product rule.
    """

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="availability_rules")
    variant = models.ForeignKey(
        Variant, null=True, blank=True, on_delete=models.CASCADE, related_name="availability_rules",
        help_text="Blank applies to all pack sizes.",
    )
    pincode = models.ForeignKey("locations.PinCode", null=True, blank=True, on_delete=models.CASCADE, related_name="availability_rules")
    pin_group = models.ForeignKey("locations.PinGroup", null=True, blank=True, on_delete=models.CASCADE, related_name="availability_rules")
    is_available = models.BooleanField("Available", default=True)
    price_override = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "product availability"
        constraints = [
            models.CheckConstraint(
                condition=(Q(pincode__isnull=False, pin_group__isnull=True) | Q(pincode__isnull=True, pin_group__isnull=False)),
                name="availability_pin_xor_group",
            ),
            models.UniqueConstraint(fields=["product", "variant", "pincode"], name="unique_avail_pin", condition=Q(pincode__isnull=False)),
            models.UniqueConstraint(fields=["product", "variant", "pin_group"], name="unique_avail_group", condition=Q(pin_group__isnull=False)),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        if bool(self.pincode_id) == bool(self.pin_group_id):
            raise ValidationError("Choose either a PIN code or a PIN group.")
        if self.variant_id and self.variant.product_id != self.product_id:
            raise ValidationError("That pack size belongs to a different product.")
        dupes = ProductAvailability.objects.filter(
            product_id=self.product_id, variant_id=self.variant_id, pincode_id=self.pincode_id, pin_group_id=self.pin_group_id
        ).exclude(pk=self.pk)
        if dupes.exists():
            raise ValidationError("A rule for this product, pack size and location already exists.")

    def __str__(self):
        target = self.pincode or self.pin_group
        what = self.variant or self.product
        return f"{what} @ {target}: {'available' if self.is_available else 'not available'}"


class StockBatch(models.Model):
    """Stock is tracked per product, variant, batch, and location (B4.6, C2)."""

    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="batches")
    location = models.ForeignKey("core.StockLocation", on_delete=models.PROTECT, related_name="batches")
    batch_code = models.CharField(max_length=40)
    quantity = models.IntegerField(default=0)
    manufactured_on = models.DateField(null=True, blank=True)
    best_before = models.DateField(null=True, blank=True)
    unit_cost = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, help_text="Cost per unit, for inventory valuation."
    )
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["best_before", "received_at"]
        verbose_name_plural = "stock batches"

    def __str__(self):
        return f"{self.variant} batch {self.batch_code} ({self.quantity})"

    @property
    def is_expired(self):
        return self.best_before is not None and self.best_before < timezone.localdate()


class StockMovement(models.Model):
    """Every change to stock with a reason (B4.6)."""

    RECEIVED = "received"
    SALE = "sale"
    CANCEL_RETURN = "cancel_return"
    WASTAGE = "wastage"
    ADJUSTMENT = "adjustment"
    REASON_CHOICES = [
        (RECEIVED, "Received"),
        (SALE, "Sale"),
        (CANCEL_RETURN, "Cancellation or return"),
        (WASTAGE, "Wastage"),
        (ADJUSTMENT, "Adjustment"),
    ]

    batch = models.ForeignKey(StockBatch, on_delete=models.CASCADE, related_name="movements")
    quantity_change = models.IntegerField()
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    note = models.CharField(max_length=255, blank=True)
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="stock_movements")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    title = models.CharField(max_length=120, blank=True)
    body = models.TextField(blank=True)
    is_verified_purchase = models.BooleanField("Verified purchase", default=False)
    is_approved = models.BooleanField("Approved", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["product", "user"], name="one_review_per_user")]

    def __str__(self):
        return f"{self.product} {self.rating}/5"
