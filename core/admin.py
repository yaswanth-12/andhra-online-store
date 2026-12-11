from django.contrib import admin

from .admin_mixins import AuditedAdmin
from .models import AuditLog, Holiday, SiteSettings, StockLocation


@admin.register(SiteSettings)
class SiteSettingsAdmin(AuditedAdmin, admin.ModelAdmin):
    fieldsets = [
        ("Store", {"fields": ["store_name", "support_email", "support_phone"]}),
        ("Compliance", {"fields": ["legal_name", "fssai_licence_number", "gstin", "store_state", "prices_include_gst"]}),
        ("Central store", {"fields": ["central_store_address", "central_store_lat", "central_store_lng"]}),
        ("Delivery clock", {"fields": ["delivery_promise_days", "default_same_day_cutoff", "working_weekdays",
                                       "express_enabled", "express_promise_days", "express_charge"]}),
        ("Orders and stock", {"fields": ["pending_order_expiry_minutes", "cancellation_window_hours", "return_window_days",
                                         "low_stock_threshold", "near_expiry_days"]}),
        ("Brand", {"fields": ["logo", "colour_primary", "colour_secondary", "colour_accent", "colour_neutral", "colour_text", "colour_support"],
                   "description": "Provisional palette from the SRS. Change it here once the packaging artwork is final; no code change is needed."}),
        ("Notify list", {"fields": ["notify_auto_send"]}),
        ("Maps and routes", {"fields": ["map_tiles", "map_tiles_url", "map_tiles_attribution", "geocoder",
                                        "geocode_max_distance_km", "route_avg_speed_kmph", "route_minutes_per_stop",
                                        "nav_max_stops_per_link"]}),
    ]

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name.startswith("colour_"):
            field.widget.input_type = "color"  # native colour picker; the value is still a #RRGGBB hex
        return field

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Holiday)
class HolidayAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["date", "name"]


@admin.register(StockLocation)
class StockLocationAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["name", "is_central"]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ["timestamp", "user", "actor", "action", "object_repr"]
    list_filter = ["action"]
    search_fields = ["object_repr", "object_id", "user__email", "actor"]
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
