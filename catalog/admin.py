from django.contrib import admin

from core.admin_mixins import AuditedAdmin

from .models import Category, DietaryTag, Product, ProductAvailability, ProductImage, Review, StockBatch, StockMovement, Variant


class ImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0


class VariantInline(admin.TabularInline):
    model = Variant
    extra = 0


class AvailabilityInline(admin.TabularInline):
    model = ProductAvailability
    extra = 0
    autocomplete_fields = ["pincode"]


@admin.register(Category)
class CategoryAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["name", "gst_rate", "hsn_code", "is_perishable_default", "sort_order"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(DietaryTag)
class DietaryTagAdmin(AuditedAdmin, admin.ModelAdmin):
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Product)
class ProductAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["name", "category", "is_visible", "available_everywhere", "is_featured", "perishable"]
    list_filter = ["category", "is_visible", "available_everywhere", "is_featured"]
    search_fields = ["name", "slug"]
    prepopulated_fields = {"slug": ["name"]}
    filter_horizontal = ["dietary_tags", "related_products"]
    inlines = [VariantInline, ImageInline, AvailabilityInline]

    @admin.display(boolean=True)
    def perishable(self, obj):
        return obj.perishable


@admin.register(Variant)
class VariantAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["product", "label", "sku", "price", "mrp", "is_active", "stock"]
    search_fields = ["sku", "product__name"]

    def stock(self, obj):
        return obj.sellable_stock()


@admin.register(ProductAvailability)
class ProductAvailabilityAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["product", "variant", "pincode", "pin_group", "is_available", "price_override"]
    list_filter = ["is_available", "pin_group"]
    search_fields = ["product__name", "pincode__code"]


@admin.register(StockBatch)
class StockBatchAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["variant", "batch_code", "quantity", "best_before", "location", "received_at"]
    list_filter = ["location"]
    search_fields = ["batch_code", "variant__sku", "variant__product__name"]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ["created_at", "batch", "quantity_change", "reason", "order", "created_by"]
    list_filter = ["reason"]

    # Movements are written only by the inventory screen and the order lifecycle, so the
    # batch quantities and the movement history can never disagree (B4.6).
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Review)
class ReviewAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["product", "user", "rating", "is_verified_purchase", "is_approved", "created_at"]
    list_filter = ["is_approved", "rating"]
