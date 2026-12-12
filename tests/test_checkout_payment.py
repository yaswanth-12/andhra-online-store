"""A3.7, A3.8, A4 and C4 criteria 10, 11, 13."""
import json
from decimal import Decimal

from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings

from catalog.models import StockBatch
from locations.models import PinCode
from orders import payments, services
from orders.models import Order, OrderStatus, PaymentAttempt, PaymentStatus

from .factories import CHECKOUT, make_world, shopper


@override_settings(PAYMENT_GATEWAY="mock")
class CheckoutTests(TestCase):
    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 2})

    def checkout(self, **overrides):
        data = dict(CHECKOUT, **overrides)
        return shopper(self.client).post("/checkout/", data)

    def test_creates_pending_order_and_redirects_to_gateway(self):
        r = self.checkout()
        self.assertEqual(r.status_code, 302)
        self.assertIn("/pay/mock/", r["Location"])
        o = Order.objects.get()
        self.assertEqual(o.status, OrderStatus.PLACED)
        self.assertEqual(o.payment_status, PaymentStatus.PENDING)
        self.assertEqual(o.grand_total, Decimal("600.00"))  # above free-delivery threshold
        self.assertEqual(o.items.get().gst_amount, Decimal("28.57"))

    def test_pin_mismatch_needs_confirmation(self):
        r = self.checkout(pincode="520010", city="Vijayawada", state="Andhra Pradesh")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Yes, deliver to the address in 520010")
        self.assertFalse(Order.objects.exists())
        r = self.checkout(pincode="520010", city="Vijayawada", state="Andhra Pradesh", confirm_pin_mismatch="on")
        self.assertEqual(r.status_code, 302)
        o = Order.objects.get()
        self.assertEqual(o.pincode.code, "520010")
        self.assertTrue(o.pin_mismatch_confirmed)

    def test_mismatch_to_non_serviceable_pin_blocks(self):
        r = self.checkout(pincode="500072", confirm_pin_mismatch="on")
        self.assertContains(r, "Checkout blocked")
        self.assertFalse(Order.objects.exists())

    def test_serviceability_recheck_blocks_checkout(self):
        PinCode.objects.filter(code="500081").update(status="inactive")
        r = shopper(self.client).post("/checkout/", CHECKOUT)
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Order.objects.exists())

    def test_stock_shortage_blocks(self):
        StockBatch.objects.update(quantity=1)
        r = self.checkout()
        # Pay was pressed: a pop-up says what changed, and nothing is created or charged.
        self.assertContains(r, 'id="stock-dialog"')
        self.assertContains(r, "Only 1 left")
        self.assertContains(r, "You asked for 2, only 1 left.")
        self.assertFalse(Order.objects.exists())
        self.assertContains(self.client.get("/cart/"), "Only 1 left")

    def test_retry_blocked_if_pin_goes_inactive(self):
        self.checkout()
        o = Order.objects.get()
        PinCode.objects.filter(code="500081").update(status="inactive")
        r = self.client.post(f"/orders/{o.number}/{o.public_token}/pay/")
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        self.assertRedirects(r, o.get_absolute_url())


@override_settings(PAYMENT_GATEWAY="mock")
class WebhookTests(TestCase):
    def setUp(self):
        self.w = make_world()
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 1})
        shopper(self.client).post("/checkout/", CHECKOUT)
        self.order = Order.objects.get()
        self.attempt = self.order.payments.get()

    def send(self, body, sig=None, event_id="evt_1"):
        sig = sig if sig is not None else payments.sign(body, settings.MOCK_WEBHOOK_SECRET)
        return self.client.post("/webhooks/mock/", body, content_type="application/json",
                                headers={"X-Mock-Signature": sig, "X-Mock-Event-Id": event_id})

    def test_browser_redirect_alone_does_not_confirm(self):
        self.client.post(f"/pay/mock/{self.attempt.gateway_order_id}/", {"outcome": "nowebhook"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, PaymentStatus.PENDING)
        self.assertEqual(self.order.status, OrderStatus.PLACED)

    def test_valid_webhook_confirms_once_and_emails(self):
        body = payments.build_mock_event(self.attempt, "success")
        self.assertEqual(self.send(body).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.PAID)
        self.assertEqual(self.order.payment_status, PaymentStatus.PAID)
        self.assertTrue(self.order.invoice_number)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("confirmed", mail.outbox[0].subject)
        # Replay is ignored
        self.send(body)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.order.history.filter(to_status="paid").count(), 1)

    def test_invalid_signature_rejected_and_flagged(self):
        body = payments.build_mock_event(self.attempt, "success")
        r = self.send(body, sig="bad")
        self.assertEqual(r.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.PLACED)
        self.assertTrue(self.order.needs_review)

    def test_amount_mismatch_flagged_not_confirmed(self):
        body = payments.build_mock_event(self.attempt, "success", amount_paise=self.attempt.amount_paise - 100)
        self.send(body)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, PaymentStatus.PENDING)
        self.assertTrue(self.order.needs_review)

    def test_failed_payment_creates_no_confirmed_order(self):
        self.send(payments.build_mock_event(self.attempt, "fail"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.PLACED)
        self.assertEqual(self.order.payment_status, PaymentStatus.FAILED)
        self.assertEqual(Order.objects.filter(payment_status=PaymentStatus.PAID).count(), 0)

    def test_expiry(self):
        from datetime import timedelta
        from django.utils import timezone
        Order.objects.filter(pk=self.order.pk).update(payment_expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(services.expire_stale_orders(), 1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, PaymentStatus.EXPIRED)
        r = self.client.post(f"/orders/{self.order.number}/{self.order.public_token}/pay/")
        self.assertIn("/pay/mock/", r["Location"])
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, PaymentStatus.PENDING)


class StockOnceTests(TestCase):
    """C4 13: stock reduces once per order and is not double-counted."""

    def setUp(self):
        self.w = make_world()
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 3})
        shopper(self.client).post("/checkout/", CHECKOUT)
        self.order = Order.objects.get()

    def stock(self):
        return self.w["variant"].sellable_stock()

    def test_deduct_and_restore_once(self):
        self.assertEqual(self.stock(), 10)
        self.assertTrue(services.deduct_stock_once(self.order))
        self.assertFalse(services.deduct_stock_once(self.order))
        self.assertEqual(self.stock(), 7)
        self.assertTrue(services.restore_stock_once(self.order))
        self.assertFalse(services.restore_stock_once(self.order))
        self.assertEqual(self.stock(), 10)

    def test_payment_does_not_touch_stock(self):
        attempt = self.order.payments.get()
        body = payments.build_mock_event(attempt, "success")
        payments.process_event(gateway_name="mock", body=body, signature=payments.sign(body, settings.MOCK_WEBHOOK_SECRET),
                               event_id="e", secret=settings.MOCK_WEBHOOK_SECRET)
        self.assertEqual(self.stock(), 10)


@override_settings(PAYMENT_GATEWAY="mock")
class CheckoutContactRule(TestCase):
    """Email accounts must give a mobile number; mobile accounts may leave email blank."""

    def setUp(self):
        from accounts.models import User

        self.w = make_world()
        self.User = User

    def go(self, user, **over):
        self.client.force_login(user)
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 1})
        return self.client.post("/checkout/", dict(CHECKOUT, **over))

    def test_email_account_must_give_a_mobile_number_and_it_is_saved(self):
        u = self.User.objects.create_user(email="e@example.com", full_name="E")
        r = self.go(u, phone="")
        self.assertContains(r, "Enter your mobile number")
        self.assertFalse(Order.objects.exists())
        page = self.client.get("/checkout/")
        self.assertContains(page, "(required)")
        r = self.client.post("/checkout/", dict(CHECKOUT, email="e@example.com", phone="98765 43210"))
        self.assertEqual(r.status_code, 302)
        u.refresh_from_db()
        self.assertEqual(u.phone, "9876543210")
        self.assertEqual(Order.objects.get().phone, "9876543210")

    def test_mobile_account_may_leave_email_blank(self):
        u = self.User.objects.create_user(phone="9123456780", full_name="P")
        r = self.go(u, email="", phone="9123456780")
        self.assertEqual(r.status_code, 302)
        o = Order.objects.get()
        self.assertEqual((o.email, o.phone), ("", "9123456780"))
        self.assertEqual(len(mail.outbox), 0)  # nothing to send to
        page = self.client.get("/checkout/")
        self.assertContains(page, "(optional)")

    def test_mobile_account_that_adds_an_email_keeps_it(self):
        u = self.User.objects.create_user(phone="9123456781", full_name="P")
        self.go(u, email="Added@Example.com", phone="9123456781")
        u.refresh_from_db()
        self.assertEqual(u.email, "added@example.com")

    def test_account_with_both_is_prefilled_and_both_required(self):
        u = self.User.objects.create_user(email="b@example.com", phone="9123456782", full_name="B")
        self.client.force_login(u)
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id})
        page = self.client.get("/checkout/")
        self.assertContains(page, 'value="b@example.com"')
        self.assertContains(page, 'value="9123456782"')
        r = self.client.post("/checkout/", dict(CHECKOUT, email=""))
        self.assertContains(r, "Enter your email address")

    def test_a_number_already_used_by_another_account_is_not_stolen(self):
        self.User.objects.create_user(phone="9123456783")
        u = self.User.objects.create_user(email="c@example.com")
        self.go(u, phone="9123456783")
        u.refresh_from_db()
        self.assertIsNone(u.phone)
