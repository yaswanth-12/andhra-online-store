"""Geocoding and distance helpers (B4.9 - B4.11)."""
import hashlib
import logging
import math
import os
from decimal import Decimal

import requests

from core.models import SiteSettings

log = logging.getLogger(__name__)


def haversine_km(a, b):
    lat1, lng1 = map(float, a)
    lat2, lng2 = map(float, b)
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def point_in_polygon(point, polygon):
    """Ray casting. point = (lat, lng); polygon = [[lat, lng], ...]."""
    y, x = float(point[0]), float(point[1])
    inside = False
    n = len(polygon)
    for i in range(n):
        y1, x1 = map(float, polygon[i])
        y2, x2 = map(float, polygon[(i + 1) % n])
        if (y1 > y) != (y2 > y):
            xin = (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1
            if x < xin:
                inside = not inside
    return inside


class GeoResult:
    def __init__(self, lat=None, lng=None, postcode="", ok=False, source=""):
        self.lat, self.lng, self.postcode, self.ok, self.source = lat, lng, postcode, ok, source


def _centroid(order):
    pin = order.pincode
    if pin.centroid_lat is None:
        return GeoResult(source="centroid")
    # Spread orders a little around the centre so separate pins remain visible
    # until a real geocoder is configured.
    h = hashlib.sha256(order.number.encode()).digest()
    dlat = (h[0] / 255 - 0.5) * 0.012
    dlng = (h[1] / 255 - 0.5) * 0.012
    return GeoResult(float(pin.centroid_lat) + dlat, float(pin.centroid_lng) + dlng, pin.code, True, "centroid")


def _query(order):
    return ", ".join(p for p in [order.ship_line1, order.ship_line2, order.ship_landmark, order.ship_city, order.ship_state, order.pincode.code, "India"] if p)


def _nominatim(order):
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": _query(order), "format": "jsonv2", "addressdetails": 1, "limit": 1, "countrycodes": "in"},
        headers={"User-Agent": os.environ.get("NOMINATIM_USER_AGENT", "andhra-online-store/1.0")}, timeout=8,
    )
    r.raise_for_status()
    data = r.json()
    if not data:
        return GeoResult(source="nominatim")
    d = data[0]
    return GeoResult(float(d["lat"]), float(d["lon"]), (d.get("address") or {}).get("postcode", "").replace(" ", ""), True, "nominatim")


def _google(order):
    key = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    if not key:
        return GeoResult(source="google")
    r = requests.get("https://maps.googleapis.com/maps/api/geocode/json",
                     params={"address": _query(order), "key": key, "region": "in"}, timeout=8)
    r.raise_for_status()
    data = r.json()
    if data.get("status") != "OK" or not data.get("results"):
        return GeoResult(source="google")
    res = data["results"][0]
    loc = res["geometry"]["location"]
    postcode = next((c["long_name"] for c in res.get("address_components", []) if "postal_code" in c.get("types", [])), "")
    return GeoResult(loc["lat"], loc["lng"], postcode, True, "google")


PROVIDERS = {"centroid": _centroid, "nominatim": _nominatim, "google": _google}


def geocode_order(order, save=True):
    """Geocode the delivery address and flag it for review when it looks wrong (B4.11)."""
    from orders.services import flag_for_review

    s = SiteSettings.get()
    pinned = order.location_source == "customer" and order.latitude is not None and order.longitude is not None
    try:
        if pinned:
            # The customer dropped a pin on the map at checkout: that beats any lookup of the typed address.
            res = GeoResult(float(order.latitude), float(order.longitude), "", True, "customer")
        else:
            res = PROVIDERS.get(s.geocoder, _centroid)(order)
    except Exception:
        log.exception("Geocoding failed for %s", order.number)
        res = GeoResult(source=s.geocoder)
    reasons = []
    if not res.ok:
        order.geocode_status = "not_found"
        reasons.append("Address could not be located on the map.")
    else:
        order.latitude = Decimal(str(round(res.lat, 6)))
        order.longitude = Decimal(str(round(res.lng, 6)))
        order.geocoded_pincode = res.postcode[:6]
        order.geocode_status = "ok"
        if not pinned:
            order.location_source = "geocoder"
        pin = order.pincode
        if pin.centroid_lat is not None:
            dist = haversine_km((res.lat, res.lng), (pin.centroid_lat, pin.centroid_lng))
            order.geocode_distance_km = Decimal(str(round(dist, 2)))
            if dist > float(s.geocode_max_distance_km):
                order.geocode_status = "far"
                where = "Customer's map pin is" if pinned else "Located"
                reasons.append(f"{where} {dist:.1f} km from the centre of PIN code {pin.code}.")
        # Compare with the PIN code the order is delivered to. When the customer confirmed an address
        # in a different PIN code at checkout (A2), that PIN code is the one they chose for delivery.
        if res.postcode and res.postcode[:6] != pin.code:
            order.geocode_status = "pin_mismatch"
            reasons.append(f"Map location is in PIN code {res.postcode[:6]}, but the order is for PIN code {pin.code}.")
    if save:
        order.save(update_fields=["latitude", "longitude", "geocoded_pincode", "geocode_status", "geocode_distance_km", "location_source"])
        for r in reasons:
            flag_for_review(order, r, actor="geocoder")
    return res, reasons


# ---------------------------------------------------------------- reverse geocoding
INDIA_BOUNDS = (6.0, 37.5, 68.0, 98.0)


def in_india(lat, lng):
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return False
    return INDIA_BOUNDS[0] <= lat <= INDIA_BOUNDS[1] and INDIA_BOUNDS[2] <= lng <= INDIA_BOUNDS[3]


def nearest_pincode(lat, lng, max_km=8.0):
    """The register PIN code whose map centre is closest, if it is within max_km."""
    from locations.models import PinCode

    best = None
    for p in PinCode.objects.exclude(centroid_lat__isnull=True):
        d = haversine_km((lat, lng), (p.centroid_lat, p.centroid_lng))
        if d <= max_km and (best is None or d < best[1]):
            best = (p, d)
    return best[0] if best else None


def _reverse_nominatim(lat, lng):
    r = requests.get(
        "https://nominatim.openstreetmap.org/reverse",
        params={"lat": lat, "lon": lng, "format": "jsonv2", "addressdetails": 1, "zoom": 18},
        headers={"User-Agent": os.environ.get("NOMINATIM_USER_AGENT", "andhra-online-store/1.0")}, timeout=6,
    )
    r.raise_for_status()
    a = r.json().get("address") or {}
    street = ", ".join(x for x in [a.get("road"), a.get("neighbourhood") or a.get("suburb")] if x)
    return {"line2": street, "city": a.get("city") or a.get("town") or a.get("county") or "",
            "state": a.get("state", ""), "pincode": (a.get("postcode") or "").replace(" ", "")[:6]}


def _reverse_google(lat, lng):
    key = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    if not key:
        return {}
    r = requests.get("https://maps.googleapis.com/maps/api/geocode/json",
                     params={"latlng": f"{lat},{lng}", "key": key, "region": "in"}, timeout=6)
    r.raise_for_status()
    data = r.json()
    if data.get("status") != "OK" or not data.get("results"):
        return {}
    comps = {}
    for c in data["results"][0].get("address_components", []):
        for t in c.get("types", []):
            comps.setdefault(t, c["long_name"])
    street = ", ".join(x for x in [comps.get("route"), comps.get("sublocality_level_1") or comps.get("sublocality")] if x)
    return {"line2": street, "city": comps.get("locality", ""), "state": comps.get("administrative_area_level_1", ""),
            "pincode": comps.get("postal_code", "")[:6]}


REVERSE_PROVIDERS = {"nominatim": _reverse_nominatim, "google": _reverse_google}


def reverse_geocode(lat, lng):
    """Address parts for a map position, to prefill the address form.

    Uses the geocoder chosen in Settings when it has one, and always falls back to
    the nearest PIN code in our register so it works with no external service."""
    out = {"line2": "", "city": "", "state": "", "pincode": "", "source": "register"}
    s = SiteSettings.get()
    provider = REVERSE_PROVIDERS.get(s.geocoder)
    if provider:
        try:
            got = provider(lat, lng)
            if got:
                out.update({k: v for k, v in got.items() if v})
                out["source"] = s.geocoder
        except Exception:
            log.warning("Reverse geocoding failed", exc_info=True)
    pin = nearest_pincode(lat, lng)
    if pin:
        if not out["pincode"]:
            out["pincode"] = pin.code
        if out["pincode"] == pin.code:
            out["city"] = out["city"] or pin.city
            out["line2"] = out["line2"] or pin.area_name
    if not out["state"] and out["pincode"][:1] in ("5",):
        out["state"] = "Telangana" if out["pincode"][:2] == "50" else "Andhra Pradesh"
    return out
