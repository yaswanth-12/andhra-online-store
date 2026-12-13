"""Cart and order totals with per-line GST (A3.6, A3.7, C1)."""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q
from django.utils import timezone

from catalog.services import offers_for_variants
from core.models import SiteSettings

from .models import Coupon, Order, PaymentStatus

TWO = Decimal("0.01")


def money(x):
    return Decimal(x).quantize(TWO, rounding=ROUND_HALF_UP)


@dataclass
class Line:
    variant: object
    quantity: int
    offer: object
    item_id: int | None = None
    unit_price: Decimal = Decimal("0")
    gross: Decimal = Decimal("0")
    discount: Decimal = Decimal("0")
    free_quantity: int = 0
    gst_rate: Decimal = Decimal("0")
    taxable_value: Decimal = Decimal("0")
    gst_amount: Decimal = Decimal("0")
    line_total: Decimal = Decimal("0")
    stock_short: bool = False

    @property
    def deliverable(self):
        return self.offer.available and not self.stock_short

    @property
    def problem(self):
        if not self.offer.available:
            return self.offer.reason
        if self.stock_short:
            return f"Only {self.offer.stock} left in stock. Reduce the quantity to continue."
        return ""


@dataclass
class Totals:
    lines: list = field(default_factory=list)
    subtotal: Decimal = Decimal("0")
    discount_total: Decimal = Decimal("0")
    delivery_charge: Decimal = Decimal("0")
    express_charge: Decimal = Decimal("0")
    gst_total: Decimal = Decimal("0")
    grand_total: Decimal = Decimal("0")
    prices_include_gst: bool = True
    coupon: Coupon | None = None
    coupon_error: str = ""
    free_delivery_gap: Decimal | None = None

    @property
    def all_deliverable(self):
        return bool(self.lines) and all(l.deliverable for l in self.lines)

    @property
    def problem_lines(self):
        return [l for l in self.lines if not l.deliverable]

    @property
    def item_count(self):
        return sum(l.quantity for l in self.lines if l.deliverable)


def coupon_problem(coupon, subtotal, user=None, email=None):
    """Return a customer-facing reason the coupon cannot be used, or ''."""
    now = timezone.now()
    if not coupon.is_active:
        return "This coupon is not active."
    if coupon.valid_from and now < coupon.valid_from:
        return "This coupon is not valid yet."
    if coupon.valid_until and now > coupon.valid_until:
        return "This coupon has expired."
    if subtotal < coupon.min_order_value:
        return f"Add items worth Rs {coupon.min_order_value - subtotal:.2f} more to use this coupon."
    used = Order.objects.filter(coupon=coupon, payment_status=PaymentStatus.PAID)
    if coupon.usage_limit is not None and used.count() >= coupon.usage_limit:
        return "This coupon has reached its usage limit."
    if coupon.per_customer_limit is not None and (user or email):
        # Signed-in customers are counted by account, so a changed email or number does not reset the limit.
        q = Q()
        if user is not None and user.is_authenticated:
            q |= Q(user=user)
        elif email:
            q |= Q(email__iexact=email)
        if q and used.filter(q).count() >= coupon.per_customer_limit:
            return "You have already used this coupon."
    return ""


def _eligible(coupon, variant):
    pids = set(coupon.products.values_list("id", flat=True))
    cids = set(coupon.categories.values_list("id", flat=True))
    if not pids and not cids:
        return True
    return variant.product_id in pids or variant.product.category_id in cids


def _apply_coupon(coupon, lines):
    eligible = [l for l in lines if l.deliverable and _eligible(coupon, l.variant)]
    if not eligible:
        return "This coupon does not apply to the items in your cart."
    if coupon.kind == Coupon.BXGY:
        group = coupon.buy_quantity + coupon.get_quantity
        if coupon.buy_quantity < 1 or coupon.get_quantity < 1:
            return "This coupon is misconfigured."
        any_free = False
        for l in eligible:
            free = (l.quantity // group) * coupon.get_quantity
            if free:
                any_free = True
                l.free_quantity = free
                l.discount = money(free * l.unit_price)
        if not any_free:
            return f"Buy {coupon.buy_quantity} of the same pack to get {coupon.get_quantity} free."
        return ""
    base = sum(l.gross for l in eligible)
    if coupon.kind == Coupon.PERCENT:
        total_discount = base * coupon.value / Decimal(100)
    else:
        total_discount = coupon.value
    if coupon.max_discount is not None:
        total_discount = min(total_discount, coupon.max_discount)
    total_discount = money(min(total_discount, base))
    # Spread the discount across lines in proportion to value, for line-level GST.
    remaining = total_discount
    for i, l in enumerate(eligible):
        if i == len(eligible) - 1:
            share = remaining
        else:
            share = money(total_discount * l.gross / base) if base else Decimal("0")
            remaining -= share
        l.discount = share
    return ""


def compute(items, pinfo, coupon=None, express=False, user=None, email=None):
    """items: iterable of (variant, quantity, item_id_or_None)."""
    s = SiteSettings.get()
    items = list(items)
    offers = offers_for_variants([v for v, _, _ in items], pinfo, for_user=user)
    t = Totals(prices_include_gst=s.prices_include_gst)
    for variant, qty, item_id in items:
        offer = offers[variant.id]
        line = Line(variant=variant, quantity=qty, offer=offer, item_id=item_id)
        line.unit_price = offer.price if offer.price is not None else variant.price
        line.gross = money(line.unit_price * qty)
        line.gst_rate = variant.product.category.gst_rate
        line.stock_short = offer.available and qty > offer.stock
        t.lines.append(line)

    t.subtotal = money(sum(l.gross for l in t.lines if l.deliverable))
    if coupon is not None:
        problem = coupon_problem(coupon, t.subtotal, user=user, email=email) or _apply_coupon(coupon, t.lines)
        if problem:
            t.coupon_error = problem
            for l in t.lines:
                l.discount = Decimal("0")
                l.free_quantity = 0
        else:
            t.coupon = coupon

    for l in t.lines:
        net = l.gross - l.discount
        rate = l.gst_rate
        if s.prices_include_gst:
            l.taxable_value = money(net * 100 / (100 + rate))
            l.gst_amount = money(net - l.taxable_value)
            l.line_total = money(net)
        else:
            l.taxable_value = money(net)
            l.gst_amount = money(net * rate / 100)
            l.line_total = money(net + l.gst_amount)

    ok = [l for l in t.lines if l.deliverable]
    t.discount_total = money(sum(l.discount for l in ok))
    t.gst_total = money(sum(l.gst_amount for l in ok))
    items_total = money(sum(l.line_total for l in ok))
    pin = pinfo.pin if pinfo else None
    if pin is not None and pinfo.is_active and ok:
        t.delivery_charge = money(pin.delivery_charge_for(t.subtotal - t.discount_total))
        if pin.free_delivery_threshold is not None and t.delivery_charge > 0:
            t.free_delivery_gap = money(pin.free_delivery_threshold - (t.subtotal - t.discount_total))
    if express and s.express_enabled:
        t.express_charge = money(s.express_charge)
    t.grand_total = money(items_total + t.delivery_charge + t.express_charge)
    return t


def compute_cart(cart, pinfo, express=False, user=None, email=None):
    if cart is None:
        return Totals(prices_include_gst=SiteSettings.get().prices_include_gst)
    items = [
        (i.variant, i.quantity, i.id)
        for i in cart.items.select_related("variant__product__category").prefetch_related("variant__product__images")
    ]
    return compute(items, pinfo, coupon=cart.coupon, express=express, user=user, email=email)
