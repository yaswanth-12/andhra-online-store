"""Back-office order lifecycle (B2, B4.7, B5)."""
import logging
from decimal import Decimal

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core import audit

from . import emails, services
from .models import Order, OrderStatus as S, PaymentAttempt, PaymentStatus, Refund

log = logging.getLogger(__name__)

ALLOWED = {
    S.PAID: [S.CONFIRMED, S.CANCELLED],
    S.CONFIRMED: [S.PACKED, S.CANCELLED],
    S.PACKED: [S.ASSIGNED, S.CANCELLED],
    S.ASSIGNED: [S.DISPATCHED, S.PACKED, S.CANCELLED],
    S.DISPATCHED: [S.DELIVERED, S.FAILED],
    S.FAILED: [S.RESCHEDULED, S.RETURNED],
    S.RESCHEDULED: [S.ASSIGNED, S.DISPATCHED, S.RETURNED, S.CANCELLED],
    S.DELIVERED: [S.RETURNED],
}
OPEN_STATUSES = [S.PAID, S.CONFIRMED, S.PACKED, S.ASSIGNED, S.DISPATCHED, S.FAILED, S.RESCHEDULED]
STAFF_OUTCOMES = [S.DELIVERED, S.FAILED, S.RESCHEDULED]


class TransitionError(Exception):
    pass


def allowed_next(order):
    return ALLOWED.get(order.status, [])


def _check(order, new):
    if new not in allowed_next(order):
        raise TransitionError(f"Cannot change {order.get_status_display()} to {S(new).label}.")


def _after(order):
    from logistics.priority import refresh_priority
    from logistics.routing import sync_route_status

    refresh_priority(order)
    sync_route_status(order)


@transaction.atomic
def change_status(order, new, *, user=None, note="", reason="", staff=None, courier="", tracking="", refund=True, actor=""):
    order = Order.objects.select_for_update().select_related("pincode").get(pk=order.pk)
    _check(order, new)
    if new == S.CONFIRMED:
        services.deduct_stock_once(order, user=user)  # "Stock reduced once" (B2)
        order.refresh_from_db()
        order.confirmed_at = timezone.now()
        order.save(update_fields=["confirmed_at"])
        from logistics.priority import compute_due_date

        order.due_date = compute_due_date(order)
        order.save(update_fields=["due_date"])
    elif new == S.ASSIGNED:
        if not staff and not courier:
            raise TransitionError("Choose a delivery staff member or a courier.")
        order.assigned_staff = staff
        order.courier_name = courier
        order.courier_tracking = tracking
        order.save(update_fields=["assigned_staff", "courier_name", "courier_tracking"])
        note = note or (f"Assigned to {staff}" if staff else f"Courier {courier} {tracking}".strip())
    elif new == S.FAILED:
        if not reason.strip():
            raise TransitionError("A reason is required for a failed delivery.")
        order.delivery_outcome_reason = reason.strip()
        order.save(update_fields=["delivery_outcome_reason"])
        note = note or reason
    elif new == S.RESCHEDULED:
        if reason:
            order.delivery_outcome_reason = reason.strip()
            order.save(update_fields=["delivery_outcome_reason"])
        note = note or reason
    elif new in (S.CANCELLED, S.RETURNED):
        services.restore_stock_once(order, user=user, note=f"Order {S(new).label.lower()}")
        order.refresh_from_db()
        note = note or reason
    services.set_status(order, new, user=user, actor=actor, note=note)
    if new in (S.CANCELLED, S.RETURNED) and refund and order.payment_status == PaymentStatus.PAID:
        refund_order(order, order.grand_total, reason or f"Order {S(new).label.lower()}", user=user)
        order.refresh_from_db()
    _after(order)
    return order


def staff_update(order, new, user, reason=""):
    """Delivery staff outcome (B5). Only for orders assigned to them."""
    if order.assigned_staff_id != user.id:
        raise TransitionError("This order is not assigned to you.")
    if new not in STAFF_OUTCOMES:
        raise TransitionError("Not allowed.")
    if new == S.FAILED and not reason.strip():
        raise TransitionError("A reason is required for a failed delivery.")
    if order.status in (S.ASSIGNED, S.RESCHEDULED) and new in (S.DELIVERED, S.FAILED):
        order = change_status(order, S.DISPATCHED, user=user, note="Out for delivery")
    return change_status(order, new, user=user, reason=reason)


# ----------------------------------------------------------------------- refunds


def _paise(amount):
    return int((Decimal(amount) * 100).to_integral_value())


def refund_order(order, amount, reason, user=None):
    order = Order.objects.get(pk=order.pk)
    amount = Decimal(amount)
    already = sum(r.amount for r in order.refunds.filter(status__in=[Refund.PENDING, Refund.PROCESSED]))
    if amount <= 0 or amount + already > order.grand_total:
        raise TransitionError("Refund amount is more than what is left to refund.")
    attempt = order.payments.filter(status=PaymentAttempt.SUCCESS).first()
    refund = Refund.objects.create(order=order, payment=attempt, amount=amount, reason=reason, created_by=user)
    try:
        if attempt is None:
            raise RuntimeError("No successful payment found for this order.")
        if attempt.gateway == "razorpay":
            r = requests.post(
                f"https://api.razorpay.com/v1/payments/{attempt.gateway_payment_id}/refund",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                json={"amount": _paise(amount), "notes": {"order": order.number, "reason": reason[:200]}}, timeout=15,
            )
            r.raise_for_status()
            refund.gateway_refund_id = r.json().get("id", "")
        else:
            refund.gateway_refund_id = f"mock_rfnd_{refund.pk}"
        refund.status = Refund.PROCESSED
    except Exception as e:
        log.exception("Refund failed for %s", order.number)
        refund.status = Refund.FAILED
        refund.error = str(e)[:255]
    refund.save()
    audit.log("order.refund", order, {"amount": str(amount), "status": refund.status, "reason": reason}, user=user)
    if refund.status == Refund.PROCESSED:
        total = already + amount
        order.payment_status = PaymentStatus.REFUNDED if total >= order.grand_total else PaymentStatus.PARTIALLY_REFUNDED
        order.save(update_fields=["payment_status", "updated_at"])
        emails.send_order_email(order, "refunded")
    else:
        services.flag_for_review(order, f"Refund of Rs {amount} failed: {refund.error}")
    return refund


def flag_open_orders_for_pin(pin, reason):
    """PIN set to Inactive: block new orders (serviceability does that) and flag open ones (B4.2, C4 8)."""
    n = 0
    for o in Order.objects.filter(pincode=pin, status__in=OPEN_STATUSES):
        services.flag_for_review(o, reason)
        n += 1
    return n
