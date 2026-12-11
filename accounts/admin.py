from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from core.admin_mixins import AuditedAdmin

from .models import Address, Favourite, User


class AddressInline(admin.StackedInline):
    model = Address
    extra = 0


@admin.register(User)
class UserAdmin(AuditedAdmin, BaseUserAdmin):
    ordering = ["-date_joined"]
    list_display = ["email", "phone", "full_name", "is_staff", "is_active", "date_joined"]
    list_filter = ["is_staff", "is_active", "groups"]
    search_fields = ["email", "phone", "full_name"]
    fieldsets = [
        (None, {"fields": ["email", "phone", "password"]}),
        ("Profile", {"fields": ["full_name", "preferred_pincode"]}),
        ("Access", {"fields": ["is_active", "is_staff", "is_superuser", "groups", "user_permissions"]}),
        ("Dates", {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email", "phone", "full_name", "password1", "password2", "is_staff", "groups"]})]
    inlines = [AddressInline]


admin.site.register(Favourite, type("FavouriteAdmin", (AuditedAdmin, admin.ModelAdmin), {}))
