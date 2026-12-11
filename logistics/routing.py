"""Route building, sequencing and navigation links (B4.10)."""
import datetime
from decimal import Decimal
from urllib.parse import urlencode

from django.db import transaction

from core import audit
from core.models import SiteSettings

from .geo import haversine_km, point_in_polygon
from .models import Route, RouteStop

ROUTABLE_STATUSES = ("confirmed", "packed", "assigned", "rescheduled")


def store_point(s=None):
    s = s or SiteSettings.get()
    if s.central_store_lat is None or s.central_store_lng is None:
        return None
    return (float(s.central_store_lat), float(s.central_store_lng))


def routable_orders():
    from orders.models import Order

    return (Order.objects.filter(status__in=ROUTABLE_STATUSES, pincode__status="active",
                                 latitude__isnull=False, longitude__isnull=False)
            .select_related("pincode", "delivery_slot", "assigned_staff").prefetch_related("items"))


def orders_in_polygon(polygon, qs=None):
    qs = routable_orders() if qs is None else qs
    return [o for o in qs if point_in_polygon((o.latitude, o.longitude), polygon)]


def _pt(o):
    return (float(o.latitude), float(o.longitude))


def sequence(orders, start):
    """Order stops: delivery-slot windows in time order; inside each window urgent and
    perishable orders first; then nearest neighbour from the current position."""
    orders = list(orders)
    windows = sorted({o.delivery_slot.start_time for o in orders if o.delivery_slot_id and o.delivery_slot})
    buckets = {w: [] for w in windows}
    flexible = []
    for o in orders:
        if o.delivery_slot_id and o.delivery_slot:
            buckets[o.delivery_slot.start_time].append(o)
        else:
            flexible.append(o)
    if windows:
        buckets[windows[0]].extend(flexible)
        groups = [buckets[w] for w in windows]
    else:
        groups = [flexible]
    out = []
    pos = start or (_pt(orders[0]) if orders else None)
    for g in groups:
        first = [o for o in g if o.priority == "urgent" or o.is_perishable]
        rest = [o for o in g if o not in first]
        for sub in (first, rest):
            remaining = list(sub)
            while remaining:
                nxt = min(remaining, key=lambda o: (haversine_km(pos, _pt(o)), o.placed_at))
                out.append(nxt)
                remaining.remove(nxt)
                pos = _pt(nxt)
    return out


def _recompute(route):
    s = SiteSettings.get()
    start = store_point(s)
    pos = start
    total_km = 0.0
    minutes = 0.0
    for stop in route.stops.select_related("order").order_by("sequence"):
        p = _pt(stop.order)
        d = haversine_km(pos, p) if pos else 0.0
        total_km += d
        minutes += d / max(s.route_avg_speed_kmph, 1) * 60 + (s.route_minutes_per_stop if pos else 0)
        stop.distance_from_prev_km = Decimal(str(round(d, 2)))
        stop.eta_minutes = int(round(minutes))
        stop.save(update_fields=["distance_from_prev_km", "eta_minutes"])
        pos = p
    route.total_distance_km = Decimal(str(round(total_km, 2)))
    route.total_minutes = int(round(minutes))
    route.save(update_fields=["total_distance_km", "total_minutes", "updated_at"])


FINISHED = ("delivered", "failed", "rescheduled", "returned", "cancelled")


def sync_route_status(order):
    """Move routes along with their orders: In progress once a stop is dispatched,
    Done once every stop has an outcome."""
    for route in Route.objects.filter(stops__order=order).exclude(status=Route.DONE).distinct():
        statuses = list(route.stops.values_list("order__status", flat=True))
        if statuses and all(st in FINISHED for st in statuses):
            new = Route.DONE
        elif any(st in ("dispatched",) + FINISHED for st in statuses):
            new = Route.IN_PROGRESS
        else:
            continue
        if new != route.status:
            route.status = new
            route.save(update_fields=["status", "updated_at"])


@transaction.atomic
def build_route(orders, *, name, method, route_date=None, staff=None, polygon=None, user=None):
    orders = [o for o in orders if o.status in ROUTABLE_STATUSES and o.latitude is not None]
    if not orders:
        raise ValueError("No orders that can be routed were selected.")
    # An order belongs to one open route at a time, so it is never planned twice.
    # A rescheduled order is free again once its earlier run has started.
    taken = set(RouteStop.objects.filter(order__in=orders).exclude(route__status=Route.DONE)
                .exclude(order__status="rescheduled", route__status=Route.IN_PROGRESS)
                .values_list("order_id", flat=True))
    skipped = [o for o in orders if o.id in taken]
    orders = [o for o in orders if o.id not in taken]
    if not orders:
        raise ValueError("These orders are already on another route. Remove them from that route first.")
    from logistics.priority import refresh_priority

    for o in orders:
        refresh_priority(o)
    seq = sequence(orders, store_point())
    route = Route.objects.create(name=name, method=method, route_date=route_date or datetime.date.today(),
                                 staff=staff, area_polygon=polygon or [], created_by=user)
    for i, o in enumerate(seq, start=1):
        RouteStop.objects.create(route=route, order=o, sequence=i)
    _recompute(route)
    audit.log("route.create", route, {"orders": [o.number for o in seq], "method": method}, user=user)
    route.skipped = skipped
    return route


@transaction.atomic
def reorder(route, order_ids, user=None):
    """Manual reorder before download. order_ids: list of order ids in the new order."""
    stops = {s.order_id: s for s in route.stops.all()}
    if set(order_ids) != set(stops):
        raise ValueError("The new order must contain exactly the stops on this route.")
    for s in stops.values():
        s.sequence += 10000
        s.save(update_fields=["sequence"])
    for i, oid in enumerate(order_ids, start=1):
        stops[oid].sequence = i
        stops[oid].save(update_fields=["sequence"])
    _recompute(route)
    audit.log("route.reorder", route, {"sequence": order_ids}, user=user)


def remove_stop(route, order_id, user=None):
    route.stops.filter(order_id=order_id).delete()
    ids = list(route.stops.order_by("sequence").values_list("order_id", flat=True))
    reorder(route, ids, user=user)


def navigation_links(route):
    """One Google Maps directions link per leg. Each link holds at most
    `nav_max_stops_per_link` intermediate stops plus a destination."""
    s = SiteSettings.get()
    pts = [_pt(st.order) for st in route.stops.select_related("order").order_by("sequence")]
    start = store_point(s)
    if start:
        pts = [start] + pts
    if len(pts) < 2:
        return []
    per = max(1, s.nav_max_stops_per_link) + 1  # new points per link
    links = []
    i = 0
    leg = 1
    while i < len(pts) - 1:
        chunk = pts[i:i + per + 1]
        origin, dest, way = chunk[0], chunk[-1], chunk[1:-1]
        params = {"api": "1", "origin": f"{origin[0]},{origin[1]}", "destination": f"{dest[0]},{dest[1]}", "travelmode": "driving"}
        if way:
            params["waypoints"] = "|".join(f"{a},{b}" for a, b in way)
        labels = list(range(0 if start else 1, len(pts) + (0 if start else 1)))
        links.append({"leg": leg, "from_stop": labels[i] if (i == 0 and not start) else labels[i + 1], "to_stop": labels[i + len(chunk) - 1],
                      "url": "https://www.google.com/maps/dir/?" + urlencode(params)})
        i += len(chunk) - 1
        leg += 1
    return links
