from django.contrib import admin

from .models import Route, RouteStop


class StopInline(admin.TabularInline):
    model = RouteStop
    extra = 0


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ["name", "route_date", "staff", "status", "total_distance_km"]
    inlines = [StopInline]
