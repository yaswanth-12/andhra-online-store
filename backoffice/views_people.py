"""Customers (B4.13), reports (B4.15), delivery staff (B5)."""
import csv
import datetime
from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalog.models import StockBatch
from core import audit
from locations.models import NotifySignup, PinCode, PinHistory
from logistics.models import Route
from orders import lifecycle
from orders.models import CustomerRequest, Order, OrderItem, OrderStatus, PaymentStatus, Refund

from .access import staff_perm

User = get_user_model()
PAID_LIKE = [PaymentStatus.PAID, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED, PaymentStatus.REFUND_PENDING]


# ---------------------------------------------------------------- customers


@staff_perm("accounts.view_user")
def customers(request):
    q = request.GET.get("q", "").strip()
    qs = User.objects.filter(is_staff=False).annotate(n_orders=Count("orders", filter=Q(orders__payment_status__in=PAID_LIKE)),
                                                      spent=Sum("orders__grand_total", filter=Q(orders__payment_status__in=PAID_LIKE))).order_by("-date_joined")
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(phone__icontains=q) | Q(full_name__icontains=q))
    audit.log("customer.list", None, {"query": q}, user=request.user)
    return render(request, "backoffice/customers.html", {"page": Paginator(qs, 50).get_page(request.GET.get("page")), "q": q,
                                                         "open_requests": CustomerRequest.objects.filter(status="open").select_related("order")})


@staff_perm("accounts.view_user")
def customer_detail(request, pk):
    c = get_object_or_404(User, pk=pk, is_staff=False)
    audit.log("customer.view", c, {}, user=request.user)  # access to customer data is logged (B4.13)
    orders = c.orders.select_related("pincode").order_by("-placed_at")
    return render(request, "backoffice/customer_detail.html", {
        "c": c, "orders": orders, "addresses": c.addresses.all(),
        "requests": CustomerRequest.objects.filter(order__user=c).select_related("order"),
        "pins": PinHistory.objects.filter(user=c)[:20],
    })


# ---------------------------------------------------------------- reports


def _range(request):
    today = timezone.localdate()
    try:
        start = datetime.date.fromisoformat(request.GET.get("from", ""))
    except ValueError:
        start = today.replace(day=1)
    try:
        end = datetime.date.fromisoformat(request.GET.get("to", ""))
    except ValueError:
        end = today
    return start, end


def build_reports(start, end):
    a = timezone.make_aware(datetime.datetime.combine(start, datetime.time.min))
    b = timezone.make_aware(datetime.datetime.combine(end + datetime.timedelta(days=1), datetime.time.min))
    paid = Order.objects.filter(paid_at__gte=a, paid_at__lt=b, payment_status__in=PAID_LIKE)
    items = OrderItem.objects.filter(order__in=paid)
    r = {}
    r["by_product"] = list(items.values("product_name").annotate(qty=Sum("quantity"), revenue=Sum("line_total")).order_by("-revenue"))
    r["by_category"] = list(items.values("variant__product__category__name").annotate(qty=Sum("quantity"), revenue=Sum("line_total")).order_by("-revenue"))
    r["by_pin"] = list(paid.values("pincode__code", "pincode__area_name").annotate(orders=Count("id"), revenue=Sum("grand_total")).order_by("-revenue"))
    r["by_area"] = list(paid.values("pincode__area_name", "pincode__city").annotate(orders=Count("id"), revenue=Sum("grand_total")).order_by("-revenue"))
    r["by_city"] = list(paid.values("pincode__city").annotate(orders=Count("id"), revenue=Sum("grand_total")).order_by("-revenue"))

    # Delivery success and failure, with reasons
    hist = defaultdict(int)
    from orders.models import OrderStatusHistory

    outcomes = OrderStatusHistory.objects.filter(created_at__gte=a, created_at__lt=b, to_status__in=["delivered", "failed"])
    for h in outcomes:
        hist[h.to_status] += 1
    total = hist["delivered"] + hist["failed"]
    r["delivery"] = {"delivered": hist["delivered"], "failed": hist["failed"],
                     "success_rate": round(hist["delivered"] * 100 / total, 1) if total else None}
    reasons = defaultdict(int)
    for h in outcomes.filter(to_status="failed"):
        reasons[(h.note or "No reason").strip()[:80]] += 1
    r["fail_reasons"] = sorted(reasons.items(), key=lambda t: -t[1])

    # GST summary by rate
    gst = defaultdict(lambda: {"taxable": Decimal(0), "gst": Decimal(0), "cgst": Decimal(0), "sgst": Decimal(0), "igst": Decimal(0)})
    from core.models import SiteSettings

    store_state = SiteSettings.get().store_state.lower()
    for i in items.select_related("order"):
        g = gst[i.gst_rate]
        g["taxable"] += i.taxable_value
        g["gst"] += i.gst_amount
        if i.order.ship_state.lower() == store_state:
            g["cgst"] += i.cgst
            g["sgst"] += i.sgst
        else:
            g["igst"] += i.gst_amount
    r["gst"] = sorted(((rate, v) for rate, v in gst.items()), key=lambda t: t[0])

    # Inventory valuation (current)
    today = timezone.localdate()
    val = []
    total_val = Decimal(0)
    for bt in StockBatch.objects.filter(quantity__gt=0).select_related("variant__product"):
        unit = bt.unit_cost if bt.unit_cost is not None else bt.variant.price
        v = unit * bt.quantity
        total_val += v
        val.append({"batch": bt, "unit": unit, "value": v, "at_cost": bt.unit_cost is not None, "expired": bt.is_expired})
    r["inventory"] = val
    r["inventory_total"] = total_val

    # Refunds and cancellations
    r["refunds"] = list(Refund.objects.filter(created_at__gte=a, created_at__lt=b).select_related("order"))
    r["refund_total"] = sum((x.amount for x in r["refunds"] if x.status == "processed"), Decimal(0))
    r["cancellations"] = Order.objects.filter(history__to_status="cancelled", history__created_at__gte=a, history__created_at__lt=b).distinct().count()
    r["returns"] = Order.objects.filter(history__to_status="returned", history__created_at__gte=a, history__created_at__lt=b).distinct().count()

    # Repeat purchase
    per_customer = defaultdict(int)
    for o in Order.objects.filter(payment_status__in=PAID_LIKE).values("user_id", "email"):
        per_customer[o["user_id"] or o["email"].lower()] += 1
    buyers = len(per_customer)
    repeat = sum(1 for n in per_customer.values() if n > 1)
    r["repeat"] = {"buyers": buyers, "repeat": repeat, "rate": round(repeat * 100 / buyers, 1) if buyers else None}

    # Demand by PIN (which areas to open next)
    signups = dict(NotifySignup.objects.filter(unsubscribed_at__isnull=True).values_list("pincode").annotate(n=Count("id")))
    searches = dict(PinHistory.objects.filter(created_at__gte=a, created_at__lt=b).values_list("pincode").annotate(n=Count("id")))
    orders_by_pin = dict(paid.values_list("pincode__code").annotate(n=Count("id")))
    statuses = dict(PinCode.objects.values_list("code", "status"))
    codes = set(signups) | set(searches) | set(orders_by_pin)
    r["demand"] = sorted(({"code": c, "status": statuses.get(c, "not in register"), "signups": signups.get(c, 0),
                           "searches": searches.get(c, 0), "orders": orders_by_pin.get(c, 0)} for c in codes),
                         key=lambda d: (-(d["signups"] * 3 + d["searches"]), d["code"]))
    r["totals"] = {"orders": paid.count(), "revenue": paid.aggregate(s=Sum("grand_total"))["s"] or 0}
    return r


@staff_perm("orders.view_reports")
def reports(request):
    start, end = _range(request)
    r = build_reports(start, end)
    export = request.GET.get("export")
    if export:
        return _export(export, r, start, end)
    return render(request, "backoffice/reports.html", {"r": r, "start": start, "end": end})


def _export(kind, r, start, end):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{kind}-{start}-{end}.csv"'
    w = csv.writer(resp)
    if kind == "products":
        w.writerow(["Product", "Quantity", "Revenue"])
        for x in r["by_product"]:
            w.writerow([x["product_name"], x["qty"], x["revenue"]])
    elif kind == "pins":
        w.writerow(["PIN", "Area", "Orders", "Revenue"])
        for x in r["by_pin"]:
            w.writerow([x["pincode__code"], x["pincode__area_name"], x["orders"], x["revenue"]])
    elif kind == "gst":
        w.writerow(["GST rate", "Taxable value", "CGST", "SGST", "IGST", "Total GST"])
        for rate, v in r["gst"]:
            w.writerow([rate, v["taxable"], v["cgst"], v["sgst"], v["igst"], v["gst"]])
    elif kind == "inventory":
        w.writerow(["SKU", "Product", "Batch", "Quantity", "Unit value", "At cost", "Value", "Best before", "Expired"])
        for x in r["inventory"]:
            b = x["batch"]
            w.writerow([b.variant.sku, str(b.variant), b.batch_code, b.quantity, x["unit"], x["at_cost"], x["value"], b.best_before, x["expired"]])
    elif kind == "demand":
        w.writerow(["PIN", "Status", "Notify sign-ups", "Searches", "Orders"])
        for d in r["demand"]:
            w.writerow([d["code"], d["status"], d["signups"], d["searches"], d["orders"]])
    else:
        w.writerow(["Unknown report"])
    return resp


# ---------------------------------------------------------------- delivery staff (B5)


def _delivery_qs(user):
    return (Order.objects.filter(assigned_staff=user, status__in=["assigned", "dispatched", "rescheduled", "failed"])
            .select_related("pincode", "delivery_slot").prefetch_related("items", "route_stops"))


@staff_perm("orders.deliver_orders")
def delivery(request):
    orders = list(_delivery_qs(request.user))
    seq = {}
    for o in orders:
        st = next((s for s in o.route_stops.all()), None)
        seq[o.id] = (st.route_id, st.sequence) if st else (10**9, 0)
    orders.sort(key=lambda o: seq[o.id])
    routes = Route.objects.filter(staff=request.user).exclude(status=Route.DONE).order_by("-route_date")[:10]
    done_today = Order.objects.filter(assigned_staff=request.user, status="delivered", delivered_at__date=timezone.localdate()).count()
    return render(request, "backoffice/delivery.html", {"orders": orders, "routes": routes, "done_today": done_today})


@require_POST
@staff_perm("orders.deliver_orders")
def delivery_update(request, number):
    order = get_object_or_404(Order, number=number)
    if order.assigned_staff_id != request.user.id:
        raise PermissionDenied
    new = request.POST.get("status")
    try:
        lifecycle.staff_update(order, new, request.user, reason=request.POST.get("reason", ""))
        messages.success(request, f"{order.number}: {OrderStatus(new).label}.")
    except lifecycle.TransitionError as e:
        messages.error(request, str(e))
    return redirect("backoffice:delivery")
