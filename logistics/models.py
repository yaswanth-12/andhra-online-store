from django.conf import settings
from django.db import models


class Route(models.Model):
    """A delivery run from the central store (B4.10)."""

    DRAFT = "draft"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    STATUS_CHOICES = [(DRAFT, "Draft"), (READY, "Ready"), (IN_PROGRESS, "In progress"), (DONE, "Done")]

    BY_PIN = "pin"
    BY_AREA = "area"
    BY_SELECTION = "selection"
    METHOD_CHOICES = [(BY_PIN, "PIN code"), (BY_AREA, "Area drawn on map"), (BY_SELECTION, "Selected orders")]

    name = models.CharField(max_length=120)
    route_date = models.DateField()
    method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    area_polygon = models.JSONField(default=list, blank=True, help_text="[[lat, lng], ...] when built from a drawn area.")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="routes")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=DRAFT)
    total_distance_km = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total_minutes = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-route_date", "-created_at"]

    def __str__(self):
        return f"{self.name} ({self.route_date})"

    def pin_summary(self):
        """PIN codes and area names on this route, for the route sheet."""
        seen = {}
        for s in self.stops.select_related("order__pincode"):
            pin = s.order.pincode
            seen[pin.code] = pin.area_name
        return ", ".join(f"{code} {area}" for code, area in sorted(seen.items()))


class RouteStop(models.Model):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    order = models.ForeignKey("orders.Order", on_delete=models.CASCADE, related_name="route_stops")
    sequence = models.PositiveIntegerField()
    distance_from_prev_km = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    eta_minutes = models.PositiveIntegerField(default=0, help_text="Estimated minutes from route start.")

    class Meta:
        ordering = ["sequence"]
        constraints = [models.UniqueConstraint(fields=["route", "order"], name="unique_route_order")]

    def __str__(self):
        return f"{self.route} stop {self.sequence}: {self.order}"
