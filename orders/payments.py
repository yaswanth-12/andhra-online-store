"""Payment gateway integration (A3.8, A4).

The order is confirmed only from a verified server-to-server webhook whose amount
matches. The browser redirect never confirms anything (C4 11).
"""
import hashlib
import hmac
import json
import logging
import secrets

import requests
from django.conf import settings
from django.db import transaction
from django.urls import reverse

from . import services
from .models import Order, OrderStatus, PaymentAttempt, PaymentStatus, WebhookEvent

log = logging.getLogger(__name__)

METHODS = [
    ("upi", "UPI"),
    ("card", "Credit or debit card"),
    ("netbanking", "Net banking"),
    ("wallet", "Wallet"),
]


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(body: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    return hmac.compare_digest(sign(body, secret), signature)


class MockGateway:
    """Local stand-in for a real gateway, for development and tests only."""

    name = "mock"

    def create_order(self, order):
        return f"mock_order_{secrets.token_hex(8)}"

    def checkout_url(self, attempt):
        return reverse("orders:mock_gateway", args=[attempt.gateway_order_id])

    @property
    def webhook_secret(self):
        return settings.MOCK_WEBHOOK_SECRET


class RazorpayGateway:
    name = "razorpay"
    api = "https://api.razorpay.com/v1"

    def create_order(self, order):
        resp = requests.post(
            f"{self.api}/orders",
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            json={
                "amount": paise(order.grand_total),
                "currency": "INR",
                "receipt": order.number,
                "notes": {"order_number": order.number},
            },
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()["id"]

    def checkout_url(self, attempt):
        return reverse("orders:razorpay_checkout", args=[attempt.gateway_order_id])

    @property
    def webhook_secret(self):
        return settings.RAZORPAY_WEBHOOK_SECRET


def gateway():
    if settings.PAYMENT_GATEWAY == "razorpay":
        return RazorpayGateway()
    return MockGateway()


def paise(amount):
    return int((amount * 100).to_integral_value())


def start_payment(order):
    """Create a gateway order for this pending order and return the URL to send the customer to."""
    gw = gateway()
    # Reuse the gateway order already made for this amount (a refresh or a second click), so one
    # order never gets several open gateway orders. Razorpay allows several tries on one order.
    open_attempt = order.payments.filter(gateway=gw.name, status=PaymentAttempt.CREATED,
                                         amount_paise=paise(order.grand_total)).first()
    if open_attempt:
        return open_attempt, gw.checkout_url(open_attempt)
    gw_order_id = gw.create_order(order)
    attempt = PaymentAttempt.objects.create(
        order=order,
        gateway=gw.name,
        gateway_order_id=gw_order_id,
        amount_paise=paise(order.grand_total),
        method=order.payment_method_preference,
    )
    return attempt, gw.checkout_url(attempt)


# ------------------------------------------------------------------ webhooks


def process_event(*, gateway_name, body: bytes, signature: str, event_id: str, secret: str):
    """Verify and apply one webhook. Returns a short result string."""
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        payload = {}
    event_type = payload.get("event", "")
    valid = verify(body, signature, secret)

    if event_id and WebhookEvent.objects.filter(gateway=gateway_name, event_id=event_id, processed=True).exists():
        return "duplicate"
    event = WebhookEvent.objects.create(
        gateway=gateway_name, event_id=event_id, event_type=event_type, signature_valid=valid, payload=payload
    )

    entity = (payload.get("payload", {}).get("payment", {}) or {}).get("entity", {}) or {}
    gw_order_id = entity.get("order_id") or (payload.get("payload", {}).get("order", {}) or {}).get("entity", {}).get("id")
    attempt = PaymentAttempt.objects.select_related("order").filter(gateway=gateway_name, gateway_order_id=gw_order_id).first()

    def done(result):
        event.processed = True
        event.result = result
        event.save(update_fields=["processed", "result"])
        return result

    if attempt is None:
        return done("unknown order")
    order = attempt.order

    if not valid:
        services.flag_for_review(order, f"Webhook {event_type} with an invalid signature was received. Not confirmed.")
        return done("invalid signature: flagged")

    if event_type in ("payment.captured", "order.paid"):
        amount = entity.get("amount")
        if amount is None:
            amount = (payload.get("payload", {}).get("order", {}) or {}).get("entity", {}).get("amount_paid")
        if amount != attempt.amount_paise or amount != paise(order.grand_total):
            services.flag_for_review(
                order, f"Webhook amount {amount} paise does not match order amount {paise(order.grand_total)} paise. Not confirmed."
            )
            attempt.status = PaymentAttempt.FAILED
            attempt.error_reason = "Amount mismatch"
            attempt.save(update_fields=["status", "error_reason", "updated_at"])
            return done("amount mismatch: flagged")
        with transaction.atomic():
            attempt.status = PaymentAttempt.SUCCESS
            attempt.gateway_payment_id = entity.get("id", "")
            attempt.method = entity.get("method", attempt.method) or attempt.method
            attempt.save(update_fields=["status", "gateway_payment_id", "method", "updated_at"])
        if order.payment_status == PaymentStatus.PAID and order.payments.filter(status=PaymentAttempt.SUCCESS).exclude(pk=attempt.pk).exists():
            # A second, separate payment for an order that is already paid (for example two tabs).
            services.flag_for_review(order, f"A second payment {attempt.gateway_payment_id} was captured for this paid order. Refund it.")
            return done("duplicate payment: flagged")
        if order.status in (OrderStatus.CANCELLED,):
            services.flag_for_review(order, "Payment captured for a cancelled order. Refund needed.")
            return done("paid after cancel: flagged")
        _, changed = services.mark_paid(order, attempt)
        return done("paid" if changed else "already paid")

    if event_type == "payment.failed":
        attempt.status = PaymentAttempt.FAILED
        attempt.gateway_payment_id = entity.get("id", "")
        attempt.error_reason = (entity.get("error_description") or "")[:255]
        attempt.save(update_fields=["status", "gateway_payment_id", "error_reason", "updated_at"])
        if order.payment_status == PaymentStatus.PENDING:
            order.payment_status = PaymentStatus.FAILED
            order.save(update_fields=["payment_status", "updated_at"])
        return done("failed")

    return done(f"ignored {event_type}")


def build_mock_event(attempt, outcome, amount_paise=None):
    """Build the JSON body the mock gateway sends, shaped like Razorpay's."""
    payment_id = f"mock_pay_{secrets.token_hex(6)}"
    entity = {
        "id": payment_id,
        "order_id": attempt.gateway_order_id,
        "amount": attempt.amount_paise if amount_paise is None else amount_paise,
        "currency": "INR",
        "method": attempt.method or "upi",
        "status": "captured" if outcome == "success" else "failed",
    }
    if outcome != "success":
        entity["error_description"] = "Payment cancelled by customer" if outcome == "cancel" else "Payment declined"
    event = "payment.captured" if outcome == "success" else "payment.failed"
    return json.dumps({"event": event, "payload": {"payment": {"entity": entity}}}).encode()
