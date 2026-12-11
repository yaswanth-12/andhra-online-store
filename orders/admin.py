from django.contrib import admin

from core.admin_mixins import AuditedAdmin

from .models import Coupon, CustomerRequest, Order, OrderItem, OrderStatusHistory, PaymentAttempt, Refund, WebhookEvent


class ItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = [f.name for f in OrderItem._meta.fields]
    can_delete = False


class HistoryInline(admin.TabularInline):
    model = OrderStatusHistory
    extra = 0
    readonly_fields = ["from_status", "to_status", "note", "changed_by", "actor", "created_at"]
    can_delete = False


class PaymentInline(admin.TabularInline):
    model = PaymentAttempt
    extra = 0
    readonly_fields = [f.name for f in PaymentAttempt._meta.fields]
    can_delete = False


@admin.register(Order)
class OrderAdmin(AuditedAdmin, admin.ModelAdmin):
    """Interim order screen. The full order management, map and routes come in part 2 (B4.7 - B4.10)."""

    list_display = ["number", "placed_at", "ship_name", "pincode", "status", "payment_status", "grand_total", "needs_review"]
    list_filter = ["status", "payment_status", "needs_review", "pincode__city"]
    search_fields = ["number", "email", "phone", "ship_name"]
    readonly_fields = ["number", "public_token", "subtotal", "discount_total", "delivery_charge", "express_charge", "gst_total",
                       "grand_total", "payment_status", "paid_at", "stock_deducted", "stock_restored", "invoice_number", "status"]
    inlines = [ItemInline, PaymentInline, HistoryInline]


@admin.register(Coupon)
class CouponAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["code", "kind", "value", "min_order_value", "valid_from", "valid_until", "is_active"]
    filter_horizontal = ["products", "categories"]


@admin.register(CustomerRequest)
class CustomerRequestAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["order", "kind", "status", "created_at"]
    list_filter = ["kind", "status"]


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ["received_at", "gateway", "event_type", "signature_valid", "processed", "result"]
    list_filter = ["gateway", "signature_valid", "processed"]
    readonly_fields = [f.name for f in WebhookEvent._meta.fields]


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = ["order", "amount", "status", "created_at", "created_by"]
    readonly_fields = [f.name for f in Refund._meta.fields]
