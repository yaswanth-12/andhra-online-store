"""Dashboard (B4.1)."""
import datetime

from django.db.models import Count, F, Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from catalog.models import StockBatch, Variant
from core.models import SiteSettings
from orders.models import Order, OrderItem, PaymentStatus

from .access import is_delivery_only, staff_perm

PAID_LIKE = [PaymentStatus.PAID, PaymentStatus.PARTIALLY_REFUNDED]


def stock_alerts():
    s = SiteSettings.get()
    today = timezone.localdate()
    low = []
    for v in Variant.objects.filter(is_active=True, product__is_deleted=False).select_related("product"):
        qty = v.sellable_stock()
        if qty <= s.low_stock_threshold:
            low.append((v, qty))
    low.sort(key=lambda t: t[1])
    near = (StockBatch.objects.filter(quantity__gt=0, best_before__isnull=False,
                                      best_before__lte=today + datetime.timedelta(days=s.near_expiry_days))
            .select_related("variant__product").order_by("best_before"))
    return low, list(near)


@staff_perm("orders.view_dashboard", "orders.deliver_orders")
def dashboard(request):
    if is_delivery_only(request.user):
        return redirect("backoffice:delivery")
    view = request.GET.get("view", "daily")
    today = timezone.localdate()
    if view == "monthly":
        start = today.replace(day=1)
    else:
        start = today
    start_dt = timezone.make_aware(datetime.datetime.combine(start, datetime.time.min))
    paid = Order.objects.filter(paid_at__gte=start_dt, payment_status__in=PAID_LIKE)
    todays = Order.objects.filter(paid_at__gte=timezone.make_aware(datetime.datetime.combine(today, datetime.time.min)), payment_status__in=PAID_LIKE)
    by_pin = (paid.values("pincode__code", "pincode__area_name", "pincode__city")
              .annotate(orders=Count("id"), revenue=Sum("grand_total")).order_by("-revenue"))
    by_city = paid.values("pincode__city").annotate(orders=Count("id"), revenue=Sum("grand_total")).order_by("-revenue")
    top = (OrderItem.objects.filter(order__in=paid).values("product_name")
           .annotate(qty=Sum("quantity"), revenue=Sum("line_total")).order_by("-qty")[:8])
    low, near = stock_alerts()
    # Daily series for the period (last 14 days, or this month by day)
    series_start = today - datetime.timedelta(days=13) if view == "daily" else start
    series = []
    d = series_start
    while d <= today:
        a = timezone.make_aware(datetime.datetime.combine(d, datetime.time.min))
        b = a + datetime.timedelta(days=1)
        agg = Order.objects.filter(paid_at__gte=a, paid_at__lt=b, payment_status__in=PAID_LIKE).aggregate(n=Count("id"), r=Sum("grand_total"))
        series.append({"date": d, "orders": agg["n"] or 0, "revenue": agg["r"] or 0})
        d += datetime.timedelta(days=1)
    max_rev = max([float(x["revenue"]) for x in series] + [1])
    for x in series:
        x["pct"] = int(float(x["revenue"]) * 100 / max_rev)
    return render(request, "backoffice/dashboard.html", {
        "view": view,
        "today_orders": todays.count(),
        "today_revenue": todays.aggregate(r=Sum("grand_total"))["r"] or 0,
        "period_orders": paid.count(),
        "period_revenue": paid.aggregate(r=Sum("grand_total"))["r"] or 0,
        "pending_dispatch": Order.objects.filter(status__in=["paid", "confirmed", "packed", "assigned", "rescheduled"]).count(),
        "awaiting_confirm": Order.objects.filter(status="paid").count(),
        "needs_review": Order.objects.filter(needs_review=True).exclude(status__in=["delivered", "cancelled", "returned"]).count(),
        "low_stock": low[:10],
        "near_expiry": near[:10],
        "top": top,
        "by_pin": by_pin,
        "by_city": by_city,
        "series": series,
    })
