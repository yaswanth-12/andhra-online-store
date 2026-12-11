"""Order map and route planning (B3, B4.9, B4.10)."""
import datetime
import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import SiteSettings
from locations.models import PinCode
from logistics import priority as prio
from logistics import routing
from logistics.models import Route
from orders import lifecycle
from orders.models import Order, OrderStatus

from .access import staff_perm
from .views_orders import delivery_staff

MAP_STATUSES = ["paid", "confirmed", "packed", "assigned", "dispatched", "failed", "rescheduled"]


def map_orders(params):
    """Only orders in serviceable (Active) PIN codes are plotted (B4.9, C4 14)."""
    qs = (Order.objects.filter(status__in=MAP_STATUSES, pincode__status=PinCode.ACTIVE)
          .select_related("pincode", "assigned_staff", "delivery_slot").prefetch_related("items"))
    if params.get("status"):
        qs = qs.filter(status=params["status"])
    if params.get("city"):
        qs = qs.filter(pincode__city=params["city"])
    if params.get("staff"):
        qs = qs.filter(assigned_staff_id=params["staff"])
    if params.get("date"):
        qs = qs.filter(placed_at__date=params["date"])
    orders = list(qs)
    for o in orders:
        prio.refresh_priority(o)
    if params.get("priority"):
        orders = [o for o in orders if o.priority == params["priority"]]
    orders.sort(key=prio.sort_key)
    return orders


def order_json(o):
    return {
        "id": o.id, "number": o.number, "lat": float(o.latitude) if o.latitude is not None else None,
        "lng": float(o.longitude) if o.longitude is not None else None,
        "placed": timezone.localtime(o.placed_at).strftime("%d %b, %I:%M %p"),
        "priority": o.priority or "", "priority_label": o.get_priority_display() if o.priority else "Set on confirmation",
        "colour": prio.COLOURS.get(o.priority or "", "#777"),
        "status": o.status, "status_label": o.get_status_display(),
        "items": [{"name": i.product_name, "pack": i.variant_label, "qty": i.quantity} for i in o.items.all()],
        "weight_kg": round(o.total_weight_grams / 1000, 2),
        "customer": o.ship_name, "phone": o.ship_phone, "address": o.address_one_line,
        "pincode": o.pincode.code, "area": o.pincode.area_name, "city": o.pincode.city,
        "slot": o.delivery_slot_label, "notes": o.delivery_notes,
        "payment": "Paid" if o.payment_status in ("paid", "partially_refunded") else o.get_payment_status_display(),
        "staff": str(o.assigned_staff) if o.assigned_staff else (o.courier_name or ""),
        "staff_id": o.assigned_staff_id, "needs_review": o.needs_review, "perishable": o.is_perishable,
        "due": o.due_date.strftime("%d %b") if o.due_date else "",
        "url": f"/staff/orders/{o.number}/",
        # Status changes offered in the map panel (B4.9). Assigning goes through the staff picker.
        "next": [{"value": s, "label": OrderStatus(s).label} for s in lifecycle.allowed_next(o) if s != OrderStatus.ASSIGNED],
    }


@staff_perm("orders.plan_routes")
def order_map(request):
    s = SiteSettings.get()
    return render(request, "backoffice/map.html", {
        "statuses": [(k, OrderStatus(k).label) for k in MAP_STATUSES],
        "cities": PinCode.objects.filter(status=PinCode.ACTIVE).values_list("city", flat=True).distinct(),
        "staff": delivery_staff(),
        "pins": PinCode.objects.filter(status=PinCode.ACTIVE),
        "store": {"lat": float(s.central_store_lat or 17.385), "lng": float(s.central_store_lng or 78.4867), "address": s.central_store_address},
        "today": timezone.localdate(),
    })


@staff_perm("orders.plan_routes")
def map_data(request):
    orders = map_orders(request.GET)
    return JsonResponse({"orders": [order_json(o) for o in orders if o.latitude is not None],
                         "unlocated": [o.number for o in orders if o.latitude is None]})


@require_POST
@staff_perm("orders.plan_routes")
def route_create(request):
    method = request.POST.get("method")
    name = request.POST.get("name") or f"Route {timezone.localtime():%d %b %H:%M}"
    date_str = request.POST.get("route_date") or str(timezone.localdate())
    staff = delivery_staff().filter(pk=request.POST.get("staff") or 0).first()
    polygon = []
    try:
        base = routing.routable_orders()
        if method == Route.BY_PIN:
            orders = list(base.filter(pincode__code=request.POST.get("pincode", "")))
        elif method == Route.BY_AREA:
            polygon = json.loads(request.POST.get("polygon") or "[]")
            if len(polygon) < 3:
                raise ValueError("Draw an area with at least three points.")
            orders = routing.orders_in_polygon(polygon, base)
        elif method == Route.BY_SELECTION:
            ids = [int(x) for x in request.POST.getlist("orders") if x.isdigit()]
            orders = list(base.filter(id__in=ids))
        else:
            raise ValueError("Choose how to build the route.")
        route = routing.build_route(orders, name=name, method=method, route_date=datetime.date.fromisoformat(date_str),
                                    staff=staff, polygon=polygon, user=request.user)
    except (ValueError, json.JSONDecodeError) as e:
        messages.error(request, str(e))
        return redirect("backoffice:map")
    n = route.stops.count()
    msg = f"Route created with {n} stop{'s' if n != 1 else ''}."
    if route.skipped:
        msg += f" {len(route.skipped)} order(s) were left out because they are already on another route."
    messages.success(request, msg)
    return redirect("backoffice:route", route.pk)


@staff_perm("orders.plan_routes")
def route_list(request):
    return render(request, "backoffice/routes.html", {"routes": Route.objects.select_related("staff").prefetch_related("stops")[:100]})


def _route_for(request, pk):
    route = get_object_or_404(Route.objects.select_related("staff"), pk=pk)
    if request.user.has_perm("orders.plan_routes"):
        return route
    if request.user.has_perm("orders.deliver_orders") and route.staff_id == request.user.id:
        return route
    raise PermissionDenied


def _stop_rows(route, show_prices):
    rows = []
    for st in route.stops.select_related("order__pincode", "order__delivery_slot").prefetch_related("order__items").order_by("sequence"):
        o = st.order
        rows.append({"seq": st.sequence, "order": o, "km": st.distance_from_prev_km, "eta": st.eta_minutes,
                     "items": ", ".join(f"{i.product_name} {i.variant_label} x{i.quantity}" for i in o.items.all()),
                     "lat": float(o.latitude), "lng": float(o.longitude), "colour": prio.COLOURS.get(o.priority or "", "#777")})
    return rows


@staff_perm("orders.plan_routes", "orders.deliver_orders")
def route_detail(request, pk):
    route = _route_for(request, pk)
    s = SiteSettings.get()
    rows = _stop_rows(route, False)
    return render(request, "backoffice/route_detail.html", {
        "route": route, "rows": rows, "links": routing.navigation_links(route), "staff": delivery_staff(),
        "store": {"lat": float(s.central_store_lat or 0), "lng": float(s.central_store_lng or 0), "address": s.central_store_address},
        "rows_json": [{"seq": r["seq"], "lat": r["lat"], "lng": r["lng"], "number": r["order"].number, "colour": r["colour"]} for r in rows],
        "can_edit": request.user.has_perm("orders.plan_routes"),
        "print_mode": request.GET.get("print") == "1",
    })


@require_POST
@staff_perm("orders.plan_routes")
def route_update(request, pk):
    route = get_object_or_404(Route, pk=pk)
    action = request.POST.get("action")
    try:
        if action == "reorder":
            ids = [int(x) for x in request.POST.get("sequence", "").split(",") if x.strip().isdigit()]
            routing.reorder(route, ids, user=request.user)
            messages.success(request, "Stop order saved.")
        elif action == "move":
            ids = list(route.stops.order_by("sequence").values_list("order_id", flat=True))
            oid = int(request.POST["order"])
            i = ids.index(oid)
            j = i - 1 if request.POST.get("dir") == "up" else i + 1
            if 0 <= j < len(ids):
                ids[i], ids[j] = ids[j], ids[i]
                routing.reorder(route, ids, user=request.user)
        elif action == "remove":
            routing.remove_stop(route, int(request.POST["order"]), user=request.user)
        elif action == "resequence":
            orders = [st.order for st in route.stops.select_related("order__delivery_slot")]
            ids = [o.id for o in routing.sequence(orders, routing.store_point())]
            routing.reorder(route, ids, user=request.user)
            messages.success(request, "Stops re-sequenced.")
        elif action == "assign":
            staff = delivery_staff().filter(pk=request.POST.get("staff") or 0).first()
            route.staff = staff
            if route.status in (Route.DRAFT, Route.READY):
                route.status = Route.READY if staff else Route.DRAFT
            route.save(update_fields=["staff", "status", "updated_at"])
            from orders import lifecycle

            for st in route.stops.select_related("order"):
                o = st.order
                if staff and o.status == OrderStatus.PACKED:
                    lifecycle.change_status(o, OrderStatus.ASSIGNED, user=request.user, staff=staff)
                elif staff and o.status in (OrderStatus.ASSIGNED, OrderStatus.RESCHEDULED):
                    o.assigned_staff = staff
                    o.save(update_fields=["assigned_staff", "updated_at"])
            messages.success(request, f"Route assigned to {staff}." if staff else "Route unassigned.")
        elif action == "delete":
            route.delete()
            messages.info(request, "Route deleted.")
            return redirect("backoffice:routes")
    except (ValueError, KeyError) as e:
        messages.error(request, str(e) or "Could not update the route.")
    return redirect("backoffice:route", route.pk)


@staff_perm("orders.plan_routes", "orders.deliver_orders")
def route_pdf(request, pk):
    route = _route_for(request, pk)
    from logistics.pdf import route_sheet_pdf

    pdf = route_sheet_pdf(route, _stop_rows(route, False), routing.navigation_links(route))
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="route-{route.pk}-{route.route_date}.pdf"'
    return resp
