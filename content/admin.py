from django.contrib import admin

from core.admin_mixins import AuditedAdmin

from .models import Banner, Post


@admin.register(Banner)
class BannerAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["title", "campaign", "starts_at", "ends_at", "is_active", "sort_order"]
    list_filter = ["is_active", "campaign"]


@admin.register(Post)
class PostAdmin(AuditedAdmin, admin.ModelAdmin):
    list_display = ["title", "kind", "published_at"]
    prepopulated_fields = {"slug": ["title"]}
    filter_horizontal = ["products"]
