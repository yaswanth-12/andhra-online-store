import datetime

from django.conf import settings
from django.core.cache import cache
from django.db import models


class SiteSettings(models.Model):
    """Singleton of business settings that must change without a code change
    (SRS Section 13 note, B4.4, B4.8)."""

    store_name = models.CharField(max_length=120, default="Andhra Online Store")
    support_email = models.EmailField(default="support@example.com")
    support_phone = models.CharField(max_length=20, blank=True)

    # Compliance (C1). Shown on product pages and invoices once filled in.
    fssai_licence_number = models.CharField(max_length=30, blank=True)
    gstin = models.CharField("GSTIN", max_length=20, blank=True)
    legal_name = models.CharField(max_length=200, blank=True)
    store_state = models.CharField(
        max_length=60, default="Telangana", help_text="State of the central store. Decides CGST+SGST or IGST on invoices."
    )
    prices_include_gst = models.BooleanField(
        default=True, help_text="If on, catalogue prices already include GST and GST is shown as a breakdown."
    )

    # Central store (open item 1). Starting point for routes.
    central_store_address = models.TextField(blank=True)
    central_store_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    central_store_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    # Delivery clock (B4.8, open items 4, 5, 7).
    delivery_promise_days = models.PositiveSmallIntegerField(default=2, help_text="Working days.")
    express_enabled = models.BooleanField(default=False)
    express_promise_days = models.PositiveSmallIntegerField(default=1)
    express_charge = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    default_same_day_cutoff = models.TimeField(default=datetime.time(14, 0))
    working_weekdays = models.CharField(
        max_length=20, default="0,1,2,3,4,5", help_text="Comma-separated weekdays, Monday=0 ... Sunday=6."
    )

    # Order rules
    pending_order_expiry_minutes = models.PositiveIntegerField(default=30)
    cancellation_window_hours = models.PositiveIntegerField(
        default=12, help_text="Customer may request cancellation within this many hours of paying."
    )
    return_window_days = models.PositiveIntegerField(
        default=2, help_text="Customer may request a return within this many days of delivery."
    )
    low_stock_threshold = models.PositiveIntegerField(default=10)
    near_expiry_days = models.PositiveIntegerField(default=15)

    # Notification list (B4.12)
    notify_auto_send = models.BooleanField(
        default=False, help_text="Email subscribers automatically when a PIN code becomes Active. Off = admin previews and sends."
    )

    # Maps, geocoding and routes (B4.9 - B4.11, open item 8)
    GEOCODER_CHOICES = [
        ("centroid", "PIN code centre only (no external service)"),
        ("nominatim", "OpenStreetMap Nominatim"),
        ("google", "Google Geocoding API (needs GOOGLE_MAPS_API_KEY)"),
    ]
    geocoder = models.CharField(max_length=20, choices=GEOCODER_CHOICES, default="centroid")
    geocode_max_distance_km = models.DecimalField(
        max_digits=6, decimal_places=2, default=5, help_text="Flag the order if the address is further than this from its PIN code centre."
    )
    route_avg_speed_kmph = models.PositiveSmallIntegerField(default=20, help_text="Used to estimate travel time between stops.")
    route_minutes_per_stop = models.PositiveSmallIntegerField(default=5)
    nav_max_stops_per_link = models.PositiveSmallIntegerField(
        default=9, help_text="Map services limit stops per navigation link; longer routes are split into legs."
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

    updated_at = models.DateTimeField(auto_now=True)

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
    is_central = models.BooleanField(default=False)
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
        return f"{self.timestamp:%Y-%m-%d %H:%M} {who} {self.action} {self.object_repr}"
