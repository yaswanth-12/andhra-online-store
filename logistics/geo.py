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
    try:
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
        pin = order.pincode
        if pin.centroid_lat is not None:
            dist = haversine_km((res.lat, res.lng), (pin.centroid_lat, pin.centroid_lng))
            order.geocode_distance_km = Decimal(str(round(dist, 2)))
            if dist > float(s.geocode_max_distance_km):
                order.geocode_status = "far"
                reasons.append(f"Located {dist:.1f} km from the centre of PIN code {pin.code}.")
        # Compare with the PIN code the order is delivered to. When the customer confirmed an address
        # in a different PIN code at checkout (A2), that PIN code is the one they chose for delivery.
        if res.postcode and res.postcode[:6] != pin.code:
            order.geocode_status = "pin_mismatch"
            reasons.append(f"Map location is in PIN code {res.postcode[:6]}, but the order is for PIN code {pin.code}.")
    if save:
        order.save(update_fields=["latitude", "longitude", "geocoded_pincode", "geocode_status", "geocode_distance_km"])
        for r in reasons:
            flag_for_review(order, r, actor="geocoder")
    return res, reasons
