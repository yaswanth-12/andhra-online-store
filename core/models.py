import datetime

from django.conf import settings
from django.core.cache import cache
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from core.validators import IMAGE_VALIDATORS


HEX = RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Use a hex colour such as #7A1F1F.")


class SiteSettings(models.Model):
    """Singleton of business settings that must change without a code change
    (SRS Section 13 note, B4.4, B4.8)."""

    store_name = models.CharField(max_length=120, default="Andhra Online Store")
    support_email = models.EmailField(default="support@example.com")
    support_phone = models.CharField(max_length=20, blank=True)

    # Compliance (C1). Shown on product pages and invoices once filled in.
    fssai_licence_number = models.CharField("FSSAI licence number", max_length=30, blank=True)
    gstin = models.CharField("GSTIN", max_length=20, blank=True)
    legal_name = models.CharField(max_length=200, blank=True, help_text="Registered business name, as on the GST certificate.")
    store_state = models.CharField(
        max_length=60, default="Telangana", help_text="State of the central store. Decides CGST+SGST or IGST on invoices."
    )
    prices_include_gst = models.BooleanField(
        default=True, help_text="If on, catalogue prices already include GST and GST is shown as a breakdown."
    )

    # Central store (open item 1). Starting point for routes.
    central_store_address = models.TextField(blank=True, help_text="Printed on invoices and route sheets.")
    central_store_lat = models.DecimalField("Central store latitude", max_digits=9, decimal_places=6, null=True, blank=True)
    central_store_lng = models.DecimalField("Central store longitude", max_digits=9, decimal_places=6, null=True, blank=True)

    # Delivery clock (B4.8, open items 4, 5, 7).
    delivery_promise_days = models.PositiveSmallIntegerField(
        "Delivery promise (working days)", default=2, help_text="How many working days after confirmation an order is due.")
    express_enabled = models.BooleanField("Offer express delivery", default=False)
    express_promise_days = models.PositiveSmallIntegerField("Express promise (working days)", default=1)
    express_charge = models.DecimalField("Express charge (₹)", max_digits=8, decimal_places=2, default=0, help_text="Added on top of the normal delivery charge.")
    default_same_day_cutoff = models.TimeField(
        "Order cut-off time", default=datetime.time(14, 0), help_text="Orders after this time count from the next working day.")
    working_weekdays = models.CharField(
        max_length=20, default="0,1,2,3,4,5", help_text="Days you deliver, as numbers separated by commas: Monday 0, Tuesday 1 ... Saturday 5, Sunday 6. "
        "Monday to Saturday is 0,1,2,3,4,5."
    )

    # Order rules
    pending_order_expiry_minutes = models.PositiveIntegerField(
        "Unpaid order expires after (minutes)", default=30, help_text="Unpaid orders are cancelled after this long and their items released.")
    cancellation_window_hours = models.PositiveIntegerField(
        default=12, help_text="Customer may request cancellation within this many hours of paying."
    )
    return_window_days = models.PositiveIntegerField(
        default=2, help_text="Customer may request a return within this many days of delivery."
    )
    low_stock_threshold = models.PositiveIntegerField("Low stock level", default=10, help_text="A pack size at or below this many units is listed as low stock.")
    near_expiry_days = models.PositiveIntegerField("Near expiry warning (days)", default=15, help_text="Batches expiring within this many days are listed as near expiry.")

    # Notification list (B4.12)
    notify_auto_send = models.BooleanField(
        "Send launch emails automatically", default=False, help_text="Email subscribers automatically when a PIN code becomes Active. Off = admin previews and sends."
    )

    # Maps, geocoding and routes (B4.9 - B4.11, open item 8)
    GEOCODER_CHOICES = [
        ("centroid", "PIN code centre only (no external service)"),
        ("nominatim", "OpenStreetMap Nominatim"),
        ("google", "Google Geocoding API (needs GOOGLE_MAPS_API_KEY)"),
    ]
    geocoder = models.CharField(max_length=20, choices=GEOCODER_CHOICES, default="centroid")
    geocode_max_distance_km = models.DecimalField(
        "Flag addresses further than (km)", max_digits=6, decimal_places=2, default=5, help_text="Flag the order if the address is further than this from its PIN code centre."
    )
    route_avg_speed_kmph = models.PositiveSmallIntegerField("Average driving speed (km/h)", default=20, help_text="Used to estimate travel time between stops.")
    route_minutes_per_stop = models.PositiveSmallIntegerField(default=5)
    nav_max_stops_per_link = models.PositiveSmallIntegerField(
        "Stops per navigation link", default=9, help_text="Map services limit stops per navigation link; longer routes are split into legs."
    )

    MAP_TILE_CHOICES = [
        ("osm", "OpenStreetMap standard (free, light use only, no key)"),
        ("carto_voyager", "CARTO Voyager (free key, MAP_TILES_API_KEY)"),
        ("carto_light", "CARTO Positron, light grey (free key, MAP_TILES_API_KEY)"),
        ("maptiler_streets", "MapTiler Streets (key, MAP_TILES_API_KEY)"),
        ("esri_street", "Esri World Street Map (no key for development; ArcGIS account for production)"),
        ("custom", "Custom tile URL (fill in the two fields below)"),
    ]
    map_tiles = models.CharField(
        "Map background", max_length=20, choices=MAP_TILE_CHOICES, default="osm",
        help_text="Background tiles for the order, route and order-detail maps. Keyed providers fall back to OpenStreetMap until the key is set.",
    )
    map_tiles_url = models.CharField(
        "Custom tile URL", max_length=300, blank=True,
        help_text="Leaflet URL template, e.g. https://tiles.example.com/{z}/{x}/{y}.png?key={key}. {key} is replaced with MAP_TILES_API_KEY.",
    )
    map_tiles_attribution = models.CharField(
        "Custom tile attribution", max_length=300, blank=True,
        help_text="Credit line the provider requires, e.g. &copy; OpenStreetMap contributors. Required by every provider's terms.",
    )

    # Brand (A3.11, open items 10 and 11). The palette is provisional, so it is a setting.
    colour_primary = models.CharField("Primary (Deep Chilli Maroon)", max_length=7, default="#7A1F1F", validators=[HEX],
                                      help_text="Header and primary buttons.")
    colour_secondary = models.CharField("Secondary (Turmeric Gold)", max_length=7, default="#D9A404", validators=[HEX],
                                        help_text="Highlights and offer badges. Never used for text on the page background.")
    colour_accent = models.CharField("Accent (Curry Leaf Green)", max_length=7, default="#2F5D3A", validators=[HEX],
                                     help_text="Success, in stock and veg indicator.")
    colour_neutral = models.CharField("Neutral (Warm Cream)", max_length=7, default="#FFF8EC", validators=[HEX],
                                      help_text="Page background and cards.")
    colour_text = models.CharField("Text (Tamarind Brown)", max_length=7, default="#3B2A1E", validators=[HEX],
                                   help_text="Body text and headings. Must reach 4.5:1 contrast on the neutral colour.")
    colour_support = models.CharField("Support (Charcoal)", max_length=7, default="#2B2B2B", validators=[HEX],
                                      help_text="Footer and secondary text.")
    logo = models.ImageField(upload_to="brand/", blank=True, validators=IMAGE_VALIDATORS, help_text="Square logo. Leave empty to use the built-in mark.")

    updated_at = models.DateTimeField(auto_now=True)

    BRAND_DEFAULTS = {"colour_primary": "#7A1F1F", "colour_secondary": "#D9A404", "colour_accent": "#2F5D3A",
                      "colour_neutral": "#FFF8EC", "colour_text": "#3B2A1E", "colour_support": "#2B2B2B"}

    def clean(self):
        from django.core.exceptions import ValidationError

        from .brand import contrast

        if contrast(self.colour_text, self.colour_neutral) < 4.5:
            raise ValidationError({"colour_text": "Text must reach a 4.5:1 contrast ratio on the neutral colour (WCAG 2.1 AA)."})
        if contrast("#FFFFFF", self.colour_primary) < 4.5:
            raise ValidationError({"colour_primary": "White button text must reach 4.5:1 contrast on the primary colour."})

    def brand_css(self):
        """CSS variables for any colour changed from the built-in palette; empty when nothing changed."""
        from .brand import css_variables

        # Rendered inside <style> with |safe, so make sure nothing can close the tag (colours are already
        # validated as #RRGGBB; this is the second lock).
        return css_variables(self).replace("<", "").replace(">", "")

    def map_tiles_config(self):
        from .maptiles import tile_config

        return tile_config(self)

    class Meta:
        verbose_name = "Site settings"
        verbose_name_plural = "Site settings"

    def __str__(self):
        return "Site settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete("site_settings")

    @classmethod
    def get(cls):
        obj = cache.get("site_settings")
        if obj is None:
            obj, _ = cls.objects.get_or_create(pk=1)
            cache.set("site_settings", obj, 60)
        return obj

    @property
    def working_weekday_set(self):
        return {int(x) for x in self.working_weekdays.split(",") if x.strip().isdigit()}


class Holiday(models.Model):
    """Public holidays excluded from the working-day calendar (B4.8)."""

    date = models.DateField(unique=True)
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date} {self.name}"


class StockLocation(models.Model):
    """Stock location. Only the central store today; more hubs later (B4.6)."""

    name = models.CharField(max_length=100, unique=True)
    is_central = models.BooleanField("Central store", default=False)
    address = models.TextField(blank=True)

    def __str__(self):
        return self.name

    @classmethod
    def central(cls):
        obj = cls.objects.filter(is_central=True).first()
        if obj is None:
            obj, _ = cls.objects.get_or_create(name="Central store", defaults={"is_central": True})
        return obj


class AuditLog(models.Model):
    """Who did what, when, and what changed (B1, C2)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries"
    )
    actor = models.CharField(max_length=150, blank=True, help_text="Label for system or webhook actions.")
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    action = models.CharField(max_length=60, db_index=True)
    object_type = models.CharField(max_length=100, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        who = self.user or self.actor or "system"
        when = timezone.localtime(self.timestamp) if timezone.is_aware(self.timestamp) else self.timestamp
        return f"{when:%Y-%m-%d %H:%M} {who} {self.action} {self.object_repr}".strip()
