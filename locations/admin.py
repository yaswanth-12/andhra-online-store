from django.contrib import admin

from core.admin_mixins import AuditedAdmin

from .models import DeliverySlot, NotifySignup, PinCode, PinGroup, PinHistory


class SlotInline(admin.TabularInline):
    model = DeliverySlot
    extra = 0


@admin.register(PinCode)
class PinCodeAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["code", "area_name", "city", "group", "status", "delivery_charge", "free_delivery_threshold", "delivery_method"]
    list_filter = ["status", "city", "group", "delivery_method"]
    search_fields = ["code", "area_name", "city"]
    inlines = [SlotInline]


@admin.register(PinGroup)
class PinGroupAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["name", "city"]


@admin.register(NotifySignup)
class NotifySignupAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["pincode", "email", "phone", "consent", "created_at", "unsubscribed_at", "notified_at"]
    list_filter = ["pincode", "consent"]
    search_fields = ["email", "pincode"]
    readonly_fields = ["unsubscribe_token", "consent_text", "created_at"]


@admin.register(PinHistory)
class PinHistoryAdmin(admin.ModelAdmin):
    list_display = ["pincode", "status_at_time", "user", "created_at"]
    list_filter = ["status_at_time"]
    search_fields = ["pincode"]
