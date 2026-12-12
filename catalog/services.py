"""Serviceability and price resolution for a PIN code (A3.1, A3.2, B4.3, B4.5, B4.6).

Every place that shows a price or lets something into the cart or an order goes
through `offers_for_variants`, so the rules cannot be bypassed by a direct URL or
by editing the cart (C4 criteria 5, 6, 12).
"""
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from locations.models import PinCode

from .models import ProductAvailability, StockBatch, Variant

UNKNOWN = "unknown"


@dataclass
class PinInfo:
    code: str = ""
    pin: PinCode | None = None

    @property
    def is_set(self):
        return bool(self.code)

    @property
    def status(self):
        if not self.code:
            return None
        return self.pin.status if self.pin else UNKNOWN

    @property
    def is_active(self):
        return self.pin is not None and self.pin.status == PinCode.ACTIVE

    @property
    def status_label(self):
        if self.pin:
            return self.pin.get_status_display()
        return "Not yet served" if self.code else ""

    @property
    def area_label(self):
        if self.pin:
            return f"{self.pin.area_name}, {self.pin.city}"
        return ""


def pin_info(code):
    code = (code or "").strip()
    if not code:
        return PinInfo()
    return PinInfo(code=code, pin=PinCode.objects.select_related("group").filter(code=code).first())


@dataclass
class Offer:
    """What a customer at a PIN code can do with one pack size."""

    variant: Variant
    available: bool
    reason: str = ""
    price: Decimal | None = None
    mrp: Decimal | None = None
    stock: int = 0
    price_visible: bool = False
    code: str = ""  # why it is unavailable: "unsold", "pin", "stock" (empty when available)
    extra: dict = field(default_factory=dict)

    @property
    def discount_percent(self):
        if self.price and self.mrp and self.mrp > self.price:
            return int(round((self.mrp - self.price) * 100 / self.mrp))
        return 0


def _on_hand_by_variant(variant_ids):
    today = timezone.localdate()
    rows = (
        StockBatch.objects.filter(variant_id__in=variant_ids, quantity__gt=0)
        .filter(Q(best_before__isnull=True) | Q(best_before__gte=today))
        .values("variant_id")
        .annotate(total=Sum("quantity"))
    )
    return {r["variant_id"]: r["total"] for r in rows}


def held_by_variant(variant_ids, exclude_order=None, for_user=None):
    """Units promised to orders whose stock is not yet taken off the shelf.

    Stock leaves the batches when staff confirm an order (B4.6). Until then it is held for:
    paid orders waiting for confirmation, and unpaid orders still inside their payment window.
    An unpaid order whose window has passed holds nothing, so its units go back on sale.
    """
    from orders.models import OrderItem, OrderStatus, PaymentStatus

    now = timezone.now()
    paid_waiting = Q(order__payment_status=PaymentStatus.PAID) & ~Q(order__status__in=[OrderStatus.CANCELLED, OrderStatus.RETURNED])
    paying_now = (Q(order__status=OrderStatus.PLACED, order__payment_expires_at__gt=now)
                  & Q(order__payment_status__in=[PaymentStatus.PENDING, PaymentStatus.FAILED]))
    qs = OrderItem.objects.filter(variant_id__in=variant_ids, order__stock_deducted=False).filter(paid_waiting | paying_now)
    if exclude_order is not None:
        qs = qs.exclude(order_id=exclude_order.pk)
    if for_user is not None and getattr(for_user, "is_authenticated", False):
        # A customer's own unpaid order does not block their own cart: placing a new order
        # replaces it (see services.create_order).
        qs = qs.exclude(Q(order__user=for_user) & ~Q(order__payment_status=PaymentStatus.PAID))
    return {r["variant_id"]: r["total"] for r in qs.values("variant_id").annotate(total=Sum("quantity"))}


def _stock_by_variant(variant_ids, exclude_order=None, for_user=None):
    """Units a customer can still buy: on the shelf minus what other orders already hold."""
    on_hand = _on_hand_by_variant(variant_ids)
    held = held_by_variant(variant_ids, exclude_order, for_user)
    return {vid: max(0, on_hand.get(vid, 0) - held.get(vid, 0)) for vid in variant_ids}


def sellable_stock(variant_ids, exclude_order=None, for_user=None):
    return _stock_by_variant(list(variant_ids), exclude_order, for_user)


def _rules_for(product_ids, pin):
    if pin is None:
        return {}
    q = Q(pincode=pin)
    if pin.group_id:
        q |= Q(pin_group_id=pin.group_id)
    rules = {}
    for r in ProductAvailability.objects.filter(q, product_id__in=product_ids):
        rules.setdefault(r.product_id, []).append(r)
    return rules


def _rank(rule, variant_id):
    """Lower is more specific. None means the rule does not apply to this variant."""
    if rule.variant_id is not None and rule.variant_id != variant_id:
        return None
    on_pin = rule.pincode_id is not None
    on_variant = rule.variant_id is not None
    return {(True, True): 0, (True, False): 1, (False, True): 2, (False, False): 3}[(on_pin, on_variant)]


def not_deliverable_message(pinfo):
    if not pinfo.is_set:
        return "Enter your PIN code to see price and availability."
    if pinfo.pin is None:
        return f"We do not deliver to PIN code {pinfo.code} yet."
    if pinfo.pin.status == PinCode.COMING_SOON:
        return f"Delivery to PIN code {pinfo.code} is coming soon."
    if pinfo.pin.status == PinCode.INACTIVE:
        return f"Delivery to PIN code {pinfo.code} is not available."
    return ""


def offers_for_variants(variants, pinfo, exclude_order=None, for_user=None):
    """Return {variant_id: Offer} for the given variants at the PIN code.
    Stock is what can still be sold (see held_by_variant); exclude_order leaves out that order's own hold."""
    variants = list(variants)
    if not variants:
        return {}
    pin = pinfo.pin if pinfo else None
    stock = _stock_by_variant([v.id for v in variants], exclude_order, for_user)
    rules = _rules_for({v.product_id for v in variants}, pin)
    pin_message = not_deliverable_message(pinfo) if pinfo else "Enter your PIN code to see price and availability."
    out = {}
    for v in variants:
        product = v.product
        qty = stock.get(v.id, 0)
        offer = Offer(variant=v, available=False, stock=qty, mrp=v.mrp)
        if not (v.is_active and product.is_visible and not product.is_deleted):
            offer.reason = "This product is not currently sold."
            offer.code = "unsold"
            out[v.id] = offer
            continue
        if not pinfo or not pinfo.is_set:
            offer.reason = pin_message
            offer.code = "pin"
            out[v.id] = offer
            continue
        # Price is shown for any PIN in the register; ordering only where Active.
        applicable = sorted(
            ((rk, r) for r in rules.get(v.product_id, []) if (rk := _rank(r, v.id)) is not None),
            key=lambda t: t[0],
        )
        price = v.price
        for _, r in applicable:
            if r.price_override is not None:
                price = r.price_override
                break
        offer.price = price
        offer.price_visible = pin is not None
        if not pinfo.is_active:
            offer.reason = pin_message
            offer.code = "pin"
            out[v.id] = offer
            continue
        allowed = applicable[0][1].is_available if applicable else product.available_everywhere
        if not allowed:
            offer.reason = f"This product is not delivered to PIN code {pinfo.code} yet."
            offer.code = "pin"
        elif qty <= 0:
            offer.reason = "This product is out of stock, so it cannot be delivered right now."
            offer.code = "stock"
        else:
            offer.available = True
        out[v.id] = offer
    return out


@dataclass
class ProductOffer:
    """Summary for a product card: the cheapest deliverable pack, or why none is."""

    product: object
    offers: list
    available: bool
    reason: str
    from_price: Decimal | None
    from_mrp: Decimal | None

    @property
    def discount_percent(self):
        if self.from_price and self.from_mrp and self.from_mrp > self.from_price:
            return int(round((self.from_mrp - self.from_price) * 100 / self.from_mrp))
        return 0


def offers_for_products(products, pinfo):
    products = list(products)
    variants = [v for p in products for v in p.variants.all() if v.is_active]
    vo = offers_for_variants(variants, pinfo)
    result = {}
    for p in products:
        offers = [vo[v.id] for v in p.variants.all() if v.id in vo]
        avail = [o for o in offers if o.available]
        priced = avail or [o for o in offers if o.price is not None]
        cheapest = min(priced, key=lambda o: o.price) if priced else None
        reason = ""
        if not avail:
            reason = offers[0].reason if offers else "This product is not currently sold."
        result[p.id] = ProductOffer(
            product=p,
            offers=offers,
            available=bool(avail),
            reason=reason,
            from_price=cheapest.price if cheapest else None,
            from_mrp=cheapest.mrp if cheapest else None,
        )
    return result
