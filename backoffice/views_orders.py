"""Order management (B2, B4.7, B4.11, B4.13)."""
import csv
import datetime
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import audit
from logistics import priority as prio
from orders import lifecycle, services
from orders.models import CustomerRequest, Order, OrderStatus, Priority

from .access import staff_perm

User = get_user_model()


def delivery_staff():
    return User.objects.filter(is_active=True, is_staff=True, groups__name="Delivery Staff").order_by("full_name")


def _filtered(request):
    qs = Order.objects.select_related("pincode", "assigned_staff").prefetch_related("items")
    f = request.GET
    if f.get("status"):
        qs = qs.filter(status=f["status"])
    elif f.get("review") != "1":
        # The default list is the work queue: orders still waiting for payment are shown only when
        # "Placed" is picked, or when they are flagged for review (for example a rejected webhook).
        qs = qs.exclude(status=OrderStatus.PLACED)
    if f.get("priority"):
        qs = qs.filter(priority=f["priority"])
    if f.get("city"):
        qs = qs.filter(pincode__city=f["city"])
    if f.get("pin"):
        qs = qs.filter(pincode__code=f["pin"])
    if f.get("staff"):
        qs = qs.filter(assigned_staff_id=f["staff"])
    if f.get("review") == "1":
        qs = qs.filter(needs_review=True)
    if f.get("date_from"):
        qs = qs.filter(placed_at__date__gte=f["date_from"])
    if f.get("date_to"):
        qs = qs.filter(placed_at__date__lte=f["date_to"])
    if f.get("q"):
        q = f["q"].strip()
        qs = qs.filter(Q(number__icontains=q) | Q(ship_name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q))
    return qs


@staff_perm("orders.view_order")
def order_list(request):
    prio.refresh_all()
    qs = _filtered(request)
    orders = sorted(qs, key=lambda o: (prio.RANK.get(o.priority, 3), o.confirmed_at or o.paid_at or o.placed_at))
    page = Paginator(orders, 50).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "backoffice/orders.html", {
        "page": page, "statuses": [(k, "Placed (awaiting payment)" if k == "placed" else l) for k, l in OrderStatus.choices], "priorities": Priority.choices,
        "cities": Order.objects.values_list("pincode__city", flat=True).distinct().order_by("pincode__city"),
        "staff": delivery_staff(), "f": request.GET, "querystring": params.urlencode(),
        "latest": Order.objects.order_by("-updated_at").values_list("updated_at", flat=True).first(),
    })


@staff_perm("orders.view_order", "orders.deliver_orders")
def orders_changed(request):
    """Lightweight poll so staff screens show delivery updates in near real time (B5)."""
    latest = Order.objects.order_by("-updated_at").values_list("updated_at", flat=True).first()
    return JsonResponse({"latest": latest.isoformat() if latest else ""})


@staff_perm("orders.export_orders")
def order_export(request):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="orders-{timezone.localdate()}.csv"'
    w = csv.writer(resp)
    w.writerow(["Order", "Placed", "Paid", "Status", "Payment", "Priority", "Due", "Customer", "Phone", "Email", "PIN", "Area", "City",
                "Items", "Subtotal", "Discount", "Delivery", "GST", "Total", "Staff", "Invoice"])
    for o in _filtered(request):
        w.writerow([o.number, timezone.localtime(o.placed_at).strftime("%Y-%m-%d %H:%M"),
                    timezone.localtime(o.paid_at).strftime("%Y-%m-%d %H:%M") if o.paid_at else "",
                    o.get_status_display(), o.get_payment_status_display(), o.get_priority_display() if o.priority else "",
                    o.due_date or "", o.ship_name, o.phone, o.email, o.pincode.code, o.pincode.area_name, o.pincode.city,
                    "; ".join(f"{i.product_name} {i.variant_label} x{i.quantity}" for i in o.items.all()),
                    o.subtotal, o.discount_total, o.delivery_charge, o.gst_total, o.grand_total,
                    o.assigned_staff or o.courier_name, o.invoice_number])
    audit.log("orders.export", None, {"filters": dict(request.GET.lists())}, user=request.user)
    return resp


@staff_perm("orders.view_order")
def order_detail(request, number):
    order = get_object_or_404(Order.objects.select_related("pincode", "user", "assigned_staff", "delivery_slot"), number=number)
    prio.refresh_priority(order)
    if order.user_id:
        audit.log("customer.view", order.user, {"via": f"order {order.number}"}, user=request.user)
    return render(request, "backoffice/order_detail.html", {
        "order": order, "items": order.items.all(), "history": order.history.select_related("changed_by"),
        "payments": order.payments.all(), "refunds": order.refunds.all(), "requests": order.requests.all(),
        "next_statuses": [(s, OrderStatus(s).label) for s in lifecycle.allowed_next(order)],
        "staff": delivery_staff(), "stops": order.route_stops.select_related("route"),
        "refundable": order.grand_total - sum(r.amount for r in order.refunds.filter(status__in=["pending", "processed"])),
    })


@require_POST
@staff_perm("orders.manage_orders", "orders.change_customerrequest")
def order_action(request, number):
    order = get_object_or_404(Order, number=number)
    action = request.POST.get("action")
    back = request.POST.get("next") or f"/staff/orders/{order.number}/"
    # Support Staff answer cancellation and return requests (B1); everything else is order management.
    if action != "request" and not request.user.has_perm("orders.manage_orders"):
        raise PermissionDenied
    if action == "request" and not request.user.has_perm("orders.change_customerrequest"):
        raise PermissionDenied
    try:
        if action == "status":
            new = request.POST.get("status")
            staff = None
            if request.POST.get("staff"):
                staff = delivery_staff().filter(pk=request.POST["staff"]).first()
            lifecycle.change_status(order, new, user=request.user, note=request.POST.get("note", ""),
                                    reason=request.POST.get("reason", ""), staff=staff,
                                    courier=request.POST.get("courier", "").strip(), tracking=request.POST.get("tracking", "").strip(),
                                    refund=request.POST.get("refund", "on") == "on")
            messages.success(request, f"Order {order.number} is now {OrderStatus(new).label}.")
        elif action == "assign":
            staff = delivery_staff().filter(pk=request.POST.get("staff")).first()
            courier = request.POST.get("courier", "").strip()
            if order.status == OrderStatus.PACKED:
                lifecycle.change_status(order, OrderStatus.ASSIGNED, user=request.user, staff=staff, courier=courier,
                                        tracking=request.POST.get("tracking", ""))
            else:
                before = {"staff": str(order.assigned_staff or ""), "courier": order.courier_name}
                order.assigned_staff, order.courier_name = staff, courier
                order.save(update_fields=["assigned_staff", "courier_name", "updated_at"])
                audit.log("order.assign", order, {"from": before, "to": {"staff": str(staff or ""), "courier": courier}}, user=request.user)
            messages.success(request, "Assignment saved.")
        elif action == "refund":
            if not request.user.has_perm("orders.refund_order"):
                raise lifecycle.TransitionError("You do not have permission to refund.")
            try:
                amount = Decimal(request.POST.get("amount", "0"))
            except InvalidOperation:
                raise lifecycle.TransitionError("Enter a valid amount.")
            r = lifecycle.refund_order(order, amount, request.POST.get("reason", "") or "Refund", user=request.user)
            (messages.success if r.status == "processed" else messages.error)(request, f"Refund {r.get_status_display().lower()}.")
        elif action == "location":
            lat, lng = Decimal(request.POST["lat"]), Decimal(request.POST["lng"])
            before = {"lat": str(order.latitude), "lng": str(order.longitude)}
            order.latitude, order.longitude = lat.quantize(Decimal("0.000001")), lng.quantize(Decimal("0.000001"))
            order.location_corrected = True
            order.geocode_status = "manual"
            order.location_source = "staff"
            order.save(update_fields=["latitude", "longitude", "location_corrected", "geocode_status", "location_source", "updated_at"])
            audit.log("order.location", order, {"from": before, "to": {"lat": str(lat), "lng": str(lng)}}, user=request.user)
            messages.success(request, "Map position updated.")
        elif action == "regeocode":
            from logistics.geo import geocode_order

            order.location_source = ""  # look up the typed address, replacing any pin
            _, reasons = geocode_order(order)
            messages.info(request, "Geocoded. " + (" ".join(reasons) if reasons else "No problems found."))
        elif action == "resolve_review":
            order.needs_review = False
            order.save(update_fields=["needs_review", "updated_at"])
            audit.log("order.review_resolved", order, {"note": request.POST.get("note", "")}, user=request.user)
            messages.success(request, "Review flag cleared.")
        elif action == "request":
            req = get_object_or_404(CustomerRequest, pk=request.POST.get("request_id"), order=order, status=CustomerRequest.OPEN)
            decision = request.POST.get("decision")
            with transaction.atomic():
                # Change the order first, so a request is never marked approved when the order could not move.
                if decision == "approve":
                    target = OrderStatus.CANCELLED if req.kind == CustomerRequest.CANCEL else OrderStatus.RETURNED
                    lifecycle.change_status(order, target, user=request.user, reason=f"Customer request: {req.reason}")
                req.status = CustomerRequest.APPROVED if decision == "approve" else CustomerRequest.REJECTED
                req.admin_note = request.POST.get("note", "")
                req.resolved_at = timezone.now()
                req.save()
                audit.log("order.request", order, {"kind": req.kind, "decision": req.status}, user=request.user)
            messages.success(request, f"Request {req.get_status_display().lower()}.")
        else:
            messages.error(request, "That action is not available for this order. Reload the page and try again.")
    except (lifecycle.TransitionError, services.CheckoutBlocked, KeyError, InvalidOperation) as e:
        messages.error(request, str(e) or "That action could not be completed.")
    from core.utils import safe_next

    return redirect(safe_next(request, f"/staff/orders/{order.number}/", value=back))


@staff_perm("orders.view_order")
def invoice(request, number):
    order = get_object_or_404(Order, number=number)
    return redirect("orders:invoice", order.number, order.public_token)


@staff_perm("orders.view_order", "orders.deliver_orders")
def packing_slip(request, number):
    order = get_object_or_404(Order.objects.select_related("pincode", "delivery_slot"), number=number)
    if not request.user.has_perm("orders.view_order") and order.assigned_staff_id != request.user.id:
        from django.core.exceptions import PermissionDenied

        raise PermissionDenied
    return render(request, "backoffice/packing_slip.html", {"orders": [order], "today": datetime.date.today()})
