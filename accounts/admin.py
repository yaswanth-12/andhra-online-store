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
    search_fields = ["account_id", "email", "phone", "full_name"]
    fieldsets = [
        (None, {"fields": ["account_id", "email", "phone", "password"]}),
        ("Profile", {"fields": ["full_name", "preferred_pincode"]}),
        ("Access", {"fields": ["is_active", "is_staff", "is_superuser", "groups"]}),
        ("Extra permissions (advanced)", {
            "classes": ["collapse"],
            "description": "Only needed for one-off exceptions. Normally the role above decides what a person can open.",
            "fields": ["user_permissions"],
        }),
        ("Dates", {"fields": ["last_login", "date_joined"]}),
    ]
    readonly_fields = ["account_id", "last_login", "date_joined"]
    filter_horizontal = ["groups", "user_permissions"]

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "password" in form.base_fields:
            form.base_fields["password"].help_text = ""
        return form

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == "groups":
            field.label = "Roles"
            field.help_text = "The role decides which back-office pages this person can open."
        elif db_field.name == "user_permissions":
            field.help_text = ""
        return field
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email", "phone", "full_name", "password1", "password2", "is_staff", "groups"]})]
    inlines = [AddressInline]


admin.site.register(Favourite, type("FavouriteAdmin", (AuditedAdmin, admin.ModelAdmin), {}))
