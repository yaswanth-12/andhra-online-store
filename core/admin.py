from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from .admin_mixins import AuditedAdmin
from .models import AuditLog, Holiday, SiteSettings, StockLocation


@admin.register(SiteSettings)
class SiteSettingsAdmin(AuditedAdmin, admin.ModelAdmin):
    fieldsets = [
        ("Store", {"fields": ["store_name", "support_email", "support_phone"], "description": "Shown in the footer, on emails and on invoices."}),
        ("Compliance", {"fields": ["legal_name", "fssai_licence_number", "gstin", "store_state", "prices_include_gst"], "description": "Printed on every invoice. Fill these in before going live."}),
        ("Central store", {"fields": ["central_store_address", "central_store_lat", "central_store_lng"], "description": "Where stock is kept and every delivery route starts."}),
        ("Delivery clock", {"fields": ["delivery_promise_days", "default_same_day_cutoff", "working_weekdays",
                                       "express_enabled", "express_promise_days", "express_charge"], "description": "The store-wide delivery promise. A PIN code can set its own delivery days and cut-off. Holidays are skipped like non-working days."}),
        ("Orders and stock", {"fields": ["pending_order_expiry_minutes", "cancellation_window_hours", "return_window_days",
                                         "low_stock_threshold", "near_expiry_days"], "description": "Time limits for customers, and the levels that put items on the Low stock and Near expiry lists."}),
        ("Brand", {"fields": ["logo", "colour_primary", "colour_secondary", "colour_accent", "colour_neutral", "colour_text", "colour_support"],
                   "description": "Starting palette. Change it here once the packaging artwork is final; the storefront and back office update within a minute."}),
        ("Notify list", {"fields": ["notify_auto_send"], "description": "People who asked to hear when their area opens."}),
        ("Maps and routes", {"fields": ["map_tiles", "map_tiles_url", "map_tiles_attribution", "geocoder",
                                        "geocode_max_distance_km", "route_avg_speed_kmph", "route_minutes_per_stop",
                                        "nav_max_stops_per_link"], "description": "Maps for the order map, route pages and order pages, and the numbers used to estimate route times."}),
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
    list_display = ["when", "who", "action", "what"]
    list_filter = ["action"]
    list_select_related = ["user"]
    search_fields = ["object_repr", "object_id", "user__email", "actor"]
    # The record page reads as a short sentence and a table of changes, not a dump of database fields.
    fieldsets = [
        (None, {"fields": ["when", "who", "action", "what", "what_changed", "ip"]}),
    ]
    readonly_fields = ["when", "who", "what", "what_changed", "action", "ip"]

    @admin.display(description="IP address")
    def ip(self, obj):
        return obj.ip_address or "-"

    @admin.display(description="When", ordering="timestamp")
    def when(self, obj):
        return timezone.localtime(obj.timestamp).strftime("%d %b %Y, %I:%M %p")

    @admin.display(description="Who")
    def who(self, obj):
        if obj.user_id:
            return obj.user.full_name or obj.user.email or obj.user.phone or "Staff member"
        return obj.actor or "System"

    @admin.display(description="Record", ordering="object_repr")
    def what(self, obj):
        kind = obj.object_type.split(".")[-1] if obj.object_type else ""
        return format_html("{} {}", kind, obj.object_repr).strip() or "-"

    @admin.display(description="What changed")
    def what_changed(self, obj):
        rows = []
        for key, value in (obj.changes or {}).items():
            label = str(key).replace("_", " ").capitalize()
            if isinstance(value, dict) and set(value) == {"from", "to"}:
                rows.append(format_html('<li><strong>{}</strong> <span class="audit-from">{}</span> <span aria-hidden="true">&rarr;</span><span class="visually-hidden">changed to</span> <span class="audit-to">{}</span></li>',
                                        label, value["from"] if value["from"] not in ("", None) else "(empty)", value["to"] if value["to"] not in ("", None) else "(empty)"))
            elif value in ("", None, [], {}):
                continue
            else:
                rows.append(format_html("<li><strong>{}</strong> {}</li>", label, value))
        if not rows:
            return "No field changes recorded."
        return format_html('<ul class="audit-changes">{}</ul>', mark_safe("".join(rows)))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
