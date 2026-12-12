"""Order creation, status changes, stock, and payment confirmation."""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from catalog.models import StockBatch, StockMovement
from core import audit
from core.models import SiteSettings

from . import emails
from .models import Order, OrderItem, OrderStatus, OrderStatusHistory, PaymentStatus

log = logging.getLogger(__name__)


class CheckoutBlocked(Exception):
    """Serviceability or stock re-check failed; checkout must stop (A3.7, C4 10)."""


def _lock_and_check_stock(lines, exclude_order=None, for_user=None):
    """Inside a transaction: lock the variants being bought, then check that enough is left.

    The row locks (SELECT ... FOR UPDATE on PostgreSQL) make two checkouts for the same item
    take turns, so the second one sees the first one's hold and cannot oversell. On SQLite the
    whole write transaction is taken up front instead (see DATABASES in settings).
    lines: [(variant, quantity, label)].
    """
    from catalog.models import Variant
    from catalog.services import sellable_stock

    ids = sorted({v.id for v, _, _ in lines})  # fixed order, so two checkouts never deadlock
    list(Variant.objects.select_for_update().filter(id__in=ids).order_by("id").values_list("id", flat=True))
    left = sellable_stock(ids, exclude_order, for_user)
    need = {}
    for v, qty, _ in lines:
        need[v.id] = need.get(v.id, 0) + qty
    for v, qty, label in lines:
        if need[v.id] > left.get(v.id, 0):
            n = left.get(v.id, 0)
            raise CheckoutBlocked(
                f"{label} has just sold out. Please update your cart." if n == 0
                else f"{label}: only {n} left now. Please reduce the quantity in your cart."
            )


# ---------------------------------------------------------------- creation


def create_order(*, totals, pinfo, contact, address, user=None, selected_pincode="", mismatch_confirmed=False,
                 slot=None, express=False, notes="", payment_method="", cart=None, checkout_key=None):
    """Create a pending (not confirmed) order that holds its stock until the payment window ends.
    Raises CheckoutBlocked. Stock check and order creation happen in one transaction."""
    if not pinfo.is_active:
        raise CheckoutBlocked(f"We cannot deliver to PIN code {pinfo.code} right now.")
    if not totals.lines:
        raise CheckoutBlocked("Your cart is empty.")
    if not totals.all_deliverable:
        raise CheckoutBlocked("Some items in your cart cannot be delivered to this PIN code. Please review your cart.")
    s = SiteSettings.get()
    with transaction.atomic():
        buyer = user if user and user.is_authenticated else None
        if buyer:
            # A new order replaces this customer's earlier unpaid ones, so they never hold stock twice.
            Order.objects.filter(user=buyer, status=OrderStatus.PLACED, stock_deducted=False,
                                 payment_status__in=[PaymentStatus.PENDING, PaymentStatus.FAILED],
                                 payment_expires_at__gt=timezone.now()).update(
                payment_status=PaymentStatus.EXPIRED, payment_expires_at=timezone.now(), updated_at=timezone.now())
        _lock_and_check_stock([(l.variant, l.quantity, f"{l.variant.product.name} ({l.variant.label})") for l in totals.lines],
                              for_user=buyer)
        order = Order.objects.create(
            checkout_key=checkout_key or None,
            source_cart=cart,
            user=user if user and user.is_authenticated else None,
            email=contact["email"],
            phone=contact["phone"],
            ship_name=address["full_name"],
            ship_phone=address["phone"],
            ship_line1=address["line1"],
            ship_line2=address.get("line2", ""),
            ship_landmark=address.get("landmark", ""),
            ship_city=address["city"],
            ship_state=address["state"],
            pincode=pinfo.pin,
            selected_pincode=selected_pincode or pinfo.code,
            pin_mismatch_confirmed=mismatch_confirmed,
            latitude=address.get("latitude"),
            longitude=address.get("longitude"),
            location_source="customer" if address.get("latitude") is not None else "",
            delivery_notes=notes,
            delivery_slot=slot,
            delivery_slot_label=slot.label if slot else "",
            is_express=bool(express and s.express_enabled),
            subtotal=totals.subtotal,
            discount_total=totals.discount_total,
            delivery_charge=totals.delivery_charge,
            express_charge=totals.express_charge,
            gst_total=totals.gst_total,
            grand_total=totals.grand_total,
            prices_include_gst=totals.prices_include_gst,
            coupon=totals.coupon,
            coupon_code=totals.coupon.code if totals.coupon else "",
            payment_method_preference=payment_method,
            payment_expires_at=timezone.now() + timedelta(minutes=s.pending_order_expiry_minutes),
        )
        for l in totals.lines:
            p = l.variant.product
            OrderItem.objects.create(
                order=order,
                variant=l.variant,
                product_name=p.name,
                variant_label=l.variant.label,
                sku=l.variant.sku,
                weight_grams=l.variant.weight_grams,
                is_perishable=p.perishable,
                hsn_code=p.category.hsn_code,
                quantity=l.quantity,
                free_quantity=l.free_quantity,
                unit_price=l.unit_price,
                discount=l.discount,
                gst_rate=l.gst_rate,
                taxable_value=l.taxable_value,
                gst_amount=l.gst_amount,
                line_total=l.line_total,
            )
        OrderStatusHistory.objects.create(order=order, to_status=OrderStatus.PLACED, note="Awaiting payment", actor="customer")
    # Addresses are geocoded when orders are placed (B4.11).
    from logistics.geo import geocode_order

    geocode_order(order)
    return order


def recheck_order(order):
    """Re-run serviceability, price and stock checks on an existing pending order before payment.
    The order's own hold does not count against it."""
    from catalog.services import offers_for_variants, pin_info

    pinfo = pin_info(order.pincode.code)
    if not pinfo.is_active:
        raise CheckoutBlocked(f"We cannot deliver to PIN code {order.pincode.code} right now, so payment is blocked.")
    items = list(order.items.select_related("variant__product"))
    if any(i.variant is None for i in items):
        raise CheckoutBlocked("An item in this order is no longer sold.")
    offers = offers_for_variants([i.variant for i in items], pinfo, exclude_order=order)
    for i in items:
        o = offers[i.variant_id]
        if not o.available:
            raise CheckoutBlocked(f"{i.product_name} ({i.variant_label}): {o.reason}")
        if o.stock < i.quantity:
            raise CheckoutBlocked(f"{i.product_name} ({i.variant_label}) has only {o.stock} left in stock.")
        if o.price != i.unit_price:
            raise CheckoutBlocked(f"The price of {i.product_name} has changed. Please place the order again from your cart.")


def renew_payment_window(order):
    """Retry payment: check again and, if the stock is still there, hold it for a new payment window.
    Done under the same locks as checkout, so a retry cannot take units someone else now holds."""
    recheck_order(order)
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        items = list(order.items.select_related("variant__product"))
        _lock_and_check_stock([(i.variant, i.quantity, f"{i.product_name} ({i.variant_label})") for i in items],
                              exclude_order=order)
        s = SiteSettings.get()
        if order.payment_status == PaymentStatus.EXPIRED:
            order.payment_status = PaymentStatus.PENDING
        order.payment_expires_at = timezone.now() + timedelta(minutes=s.pending_order_expiry_minutes)
        order.save(update_fields=["payment_status", "payment_expires_at", "updated_at"])
    return order


# ---------------------------------------------------------------- status


STATUS_EMAILS = {
    OrderStatus.DISPATCHED: "dispatched",
    OrderStatus.DELIVERED: "delivered",
}


def set_status(order, new_status, *, user=None, actor="", note=""):
    old = order.status
    if old == new_status:
        return order
    order.status = new_status
    fields = ["status", "updated_at"]
    if new_status == OrderStatus.DELIVERED:
        order.delivered_at = timezone.now()
        fields.append("delivered_at")
    if new_status == OrderStatus.CONFIRMED and not order.confirmed_at:
        order.confirmed_at = timezone.now()
        fields.append("confirmed_at")
    order.save(update_fields=fields)
    OrderStatusHistory.objects.create(order=order, from_status=old, to_status=new_status, note=note, changed_by=user, actor=actor)
    audit.log("order.status", order, {"status": {"from": old, "to": new_status}, "note": note}, user=user, actor=actor)
    if new_status in STATUS_EMAILS:
        emails.send_order_email(order, STATUS_EMAILS[new_status])
    return order


def flag_for_review(order, reason, actor="system"):
    order.needs_review = True
    order.review_reason = (order.review_reason + "\n" if order.review_reason else "") + reason
    order.save(update_fields=["needs_review", "review_reason", "updated_at"])
    audit.log("order.flagged", order, {"reason": reason}, actor=actor)


def expire_stale_orders(now=None):
    """Pending orders whose payment window has passed are marked expired (A4)."""
    now = now or timezone.now()
    qs = Order.objects.filter(
        status=OrderStatus.PLACED,
        payment_status__in=[PaymentStatus.PENDING, PaymentStatus.FAILED],
        payment_expires_at__lt=now,
    )
    return qs.update(payment_status=PaymentStatus.EXPIRED, updated_at=now)


def _financial_year(d):
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def assign_invoice_number(order):
    if order.invoice_number:
        return
    today = timezone.localdate()
    fy = _financial_year(today)
    prefix = f"INV/{fy}/"
    with transaction.atomic():
        last = (
            Order.objects.select_for_update()
            .filter(invoice_number__startswith=prefix)
            .order_by("-invoice_number")
            .values_list("invoice_number", flat=True)
            .first()
        )
        seq = int(last.rsplit("/", 1)[1]) + 1 if last else 1
        order.invoice_number = f"{prefix}{seq:05d}"
        order.save(update_fields=["invoice_number"])


def mark_paid(order, attempt, *, actor="gateway webhook"):
    """Only called after a verified webhook with a matching amount (A4, C4 11)."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.payment_status == PaymentStatus.PAID:
            return order, False
        was_expired = order.is_payment_expired
        sold_out = None
        if was_expired:
            # The hold lapsed before the money arrived, so someone else may have bought the units.
            items = list(order.items.select_related("variant__product"))
            if any(i.variant is None for i in items):
                sold_out = "An item is no longer sold"
            else:
                try:
                    _lock_and_check_stock([(i.variant, i.quantity, f"{i.product_name} ({i.variant_label})") for i in items],
                                          exclude_order=order)
                except CheckoutBlocked as e:
                    sold_out = str(e)
        order.payment_status = PaymentStatus.PAID
        order.paid_at = timezone.now()
        order.save(update_fields=["payment_status", "paid_at", "updated_at"])
        set_status(order, OrderStatus.PAID, actor=actor, note=f"Payment {attempt.gateway_payment_id} verified by webhook")
        if sold_out is None:
            assign_invoice_number(order)
            if was_expired:
                flag_for_review(order, "Payment arrived after the payment window expired. Stock was still available.")
            if not order.pincode.is_active:
                flag_for_review(order, f"PIN code {order.pincode.code} is no longer active.")
    if sold_out is not None:
        # Paid too late and the stock is gone: cancel and refund in full straight away.
        from .lifecycle import change_status

        order = change_status(order, OrderStatus.CANCELLED, actor="system",
                              reason=f"Payment arrived after the payment window and the stock had sold out ({sold_out}). Full refund issued.")
        flag_for_review(order, "Late payment for sold-out stock: order cancelled and refunded automatically. Check the refund went through.")
        return order, True
    _empty_paid_cart(order)
    emails.send_order_email(order, "confirmation")
    return order, True


def _empty_paid_cart(order):
    """Remove the paid items from the cart they came from, for guests and signed-in customers alike.

    Only lines added before the order was placed are removed, so anything the customer added
    while paying stays in the cart. A coupon used by this order is taken off the cart too.
    """
    from django.db.models import Q

    from .models import Cart, CartItem

    carts = Q(pk=order.source_cart_id) if order.source_cart_id else Q(pk__in=[])
    if order.user_id:
        carts |= Q(user_id=order.user_id)
    cart_ids = list(Cart.objects.filter(carts).values_list("pk", flat=True))
    CartItem.objects.filter(cart_id__in=cart_ids, variant_id__in=order.items.values("variant_id"),
                            added_at__lte=order.placed_at).delete()
    if order.coupon_code:
        Cart.objects.filter(pk__in=cart_ids, coupon__code=order.coupon_code).update(coupon=None)


# ---------------------------------------------------------------- stock (B4.6)


def deduct_stock_once(order, user=None):
    """Reduce stock for an order exactly once, earliest best-before first."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.stock_deducted:
            return False
        today = timezone.localdate()
        for item in order.items.select_related("variant"):
            need = item.quantity
            batches = (
                StockBatch.objects.select_for_update()
                .filter(variant=item.variant, quantity__gt=0)
                .filter(Q(best_before__isnull=True) | Q(best_before__gte=today))
                .order_by(F("best_before").asc(nulls_last=True), "received_at")
            )
            for b in batches:
                if need <= 0:
                    break
                take = min(need, b.quantity)
                b.quantity -= take
                b.save(update_fields=["quantity"])
                StockMovement.objects.create(batch=b, quantity_change=-take, reason=StockMovement.SALE, order=order, created_by=user)
                need -= take
            if need > 0:
                raise CheckoutBlocked(f"Not enough stock for {item.product_name} ({item.variant_label}).")
        order.stock_deducted = True
        order.save(update_fields=["stock_deducted"])
    return True


def restore_stock_once(order, user=None, note="Order cancelled"):
    """Put stock back once on cancellation or return; never twice, never if not deducted."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if not order.stock_deducted or order.stock_restored:
            return False
        for mv in StockMovement.objects.filter(order=order, reason=StockMovement.SALE).select_related("batch"):
            b = StockBatch.objects.select_for_update().get(pk=mv.batch_id)
            b.quantity += -mv.quantity_change
            b.save(update_fields=["quantity"])
            StockMovement.objects.create(
                batch=b, quantity_change=-mv.quantity_change, reason=StockMovement.CANCEL_RETURN, order=order, note=note, created_by=user
            )
        order.stock_restored = True
        order.save(update_fields=["stock_restored"])
    return True
