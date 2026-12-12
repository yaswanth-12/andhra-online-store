import datetime
from decimal import Decimal

from django.utils import timezone

from catalog.models import Category, Product, StockBatch, Variant
from core.models import StockLocation
from locations.models import DeliverySlot, PinCode, PinGroup


def make_world():
    from django.core.cache import cache

    cache.clear()  # SiteSettings is cached; tests roll back the database but not the cache
    grp = PinGroup.objects.create(name="Hyd West", city="Hyderabad")
    vgrp = PinGroup.objects.create(name="Vijayawada", city="Vijayawada")
    active = PinCode.objects.create(code="500081", city="Hyderabad", area_name="Madhapur", group=grp, status="active",
                                    delivery_charge=Decimal("40"), free_delivery_threshold=Decimal("500"))
    active2 = PinCode.objects.create(code="520010", city="Vijayawada", area_name="Benz Circle", group=vgrp, status="active",
                                     delivery_charge=Decimal("30"))
    soon = PinCode.objects.create(code="500072", city="Hyderabad", area_name="Kukatpally", group=grp, status="coming_soon")
    inactive = PinCode.objects.create(code="500008", city="Hyderabad", area_name="Golconda", group=grp, status="inactive")
    cat = Category.objects.create(name="Pickles", slug="pickles", gst_rate=Decimal("5"), is_perishable_default=True)
    product = Product.objects.create(category=cat, name="Avakaya", slug="avakaya")
    v = Variant.objects.create(product=product, label="500 g", weight_grams=500, sku="AVK-500", price=Decimal("300"))
    loc = StockLocation.central()
    StockBatch.objects.create(variant=v, location=loc, batch_code="B1", quantity=10,
                              best_before=timezone.localdate() + datetime.timedelta(days=30))
    return {"active": active, "active2": active2, "soon": soon, "inactive": inactive, "group": grp, "vgroup": vgrp,
            "category": cat, "product": product, "variant": v, "location": loc}


CHECKOUT = {
    "email": "guest@example.com", "phone": "9876543210", "full_name": "Guest", "ship_phone": "9876543210",
    "line1": "Flat 1", "city": "Hyderabad", "state": "Telangana", "pincode": "500081",
    "payment_method": "upi", "accept_terms": "on",
}


def shopper(client, email="guest@example.com", phone=None):
    """Sign the test client in as a customer (orders need an account), keeping its session cart."""
    from django.contrib.auth import get_user_model
    from orders.cart import merge_session_cart

    if "_auth_user_id" in client.session:
        return client
    cart_id = client.session.get("cart_id")
    User = get_user_model()
    user = User.objects.filter(email=email).first() or User.objects.create_user(
        email=email, phone=phone, full_name="Guest")
    client.force_login(user)
    merge_session_cart(cart_id, user)
    return client
