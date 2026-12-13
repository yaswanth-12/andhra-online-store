"""Last units: stock is held from order creation, re-checked at every step, and never oversold."""
import threading
import unittest
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import User
from catalog.models import StockBatch
from orders import payments, services
from orders.models import Order, OrderStatus, PaymentAttempt, PaymentStatus, Refund

from .factories import CHECKOUT, make_world


def buyer(email, variant, qty=2):
    c = Client()
    c.force_login(User.objects.create_user(email=email, full_name=email.split("@")[0]))
    c.post("/pincode/", {"pincode": "500081"})
    c.post("/cart/add/", {"variant": variant.id, "quantity": qty})
    return c


def pay(order, amount=None):
    attempt = order.payments.order_by("-created_at").first()
    body = payments.build_mock_event(attempt, "success", amount_paise=amount)
    return payments.process_event(gateway_name="mock", body=body, signature=payments.sign(body, settings.MOCK_WEBHOOK_SECRET),
                                  event_id=f"evt_{attempt.pk}_{timezone.now().timestamp()}", secret=settings.MOCK_WEBHOOK_SECRET)


@override_settings(PAYMENT_GATEWAY="mock")
class LastUnits(TestCase):
    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]
        StockBatch.objects.filter(variant=self.v).update(quantity=2)
        self.a = buyer("a@example.com", self.v)
        self.b = buyer("b@example.com", self.v)

    def checkout(self, c, **over):
        return c.post("/checkout/", dict(CHECKOUT, checkout_key=over.pop("key", ""), **over))

    def test_first_to_pay_holds_the_stock_second_is_stopped_before_paying(self):
        r = self.checkout(self.a)
        self.assertIn("/pay/mock/", r["Location"])
        # B's cart now shows the item as short, and checkout refuses before any payment starts.
        self.assertContains(self.b.get("/cart/"), "out of stock")
        r = self.b.post("/checkout/", CHECKOUT)
        self.assertContains(r, 'id="stock-dialog"')
        self.assertContains(r, "Out of stock")
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        # Shelf stock is untouched until staff confirm (B4.6); the hold is what stops B.
        self.assertEqual(StockBatch.objects.get(variant=self.v).quantity, 2)

    def test_order_creation_rechecks_stock_under_a_lock(self):
        # Even if B got past the page checks at the same moment, order creation checks again.
        self.checkout(self.a)
        from catalog.services import offers_for_variants
        real = offers_for_variants
        with mock.patch("orders.pricing.offers_for_variants", side_effect=lambda vs, p, exclude_order=None, for_user=None: real(vs, p, exclude_order=Order.objects.first())):
            r = self.checkout(self.b)
        self.assertContains(r, "just sold out")
        self.assertEqual(Order.objects.count(), 1)

    def test_hold_ends_with_the_payment_window_then_a_late_payment_is_refunded(self):
        self.checkout(self.a)
        a_order = Order.objects.get()
        Order.objects.filter(pk=a_order.pk).update(payment_expires_at=timezone.now() - timedelta(minutes=1))
        r = self.checkout(self.b)  # A's hold lapsed, so B can buy
        self.assertIn("/pay/mock/", r["Location"])
        b_order = Order.objects.exclude(pk=a_order.pk).get()
        self.assertEqual(pay(b_order), "paid")
        # A's money arrives after the window, but the units are now B's: cancel and refund A in full.
        self.assertEqual(pay(a_order), "paid")
        a_order.refresh_from_db()
        self.assertEqual(a_order.status, OrderStatus.CANCELLED)
        self.assertEqual(a_order.payment_status, PaymentStatus.REFUNDED)
        self.assertEqual(Refund.objects.get(order=a_order).amount, a_order.grand_total)
        self.assertFalse(a_order.invoice_number)
        b_order.refresh_from_db()
        self.assertEqual((b_order.status, b_order.payment_status), (OrderStatus.PAID, PaymentStatus.PAID))

    def test_late_payment_is_kept_when_stock_is_still_there(self):
        self.checkout(self.a)
        o = Order.objects.get()
        Order.objects.filter(pk=o.pk).update(payment_expires_at=timezone.now() - timedelta(minutes=1))
        pay(o)
        o.refresh_from_db()
        self.assertEqual(o.status, OrderStatus.PAID)
        self.assertTrue(o.invoice_number)

    def test_retry_payment_is_blocked_if_someone_else_now_holds_the_stock(self):
        self.checkout(self.a)
        a_order = Order.objects.get()
        Order.objects.filter(pk=a_order.pk).update(payment_expires_at=timezone.now() - timedelta(minutes=1))
        self.checkout(self.b)
        r = self.a.post(f"/orders/{a_order.number}/{a_order.public_token}/pay/", follow=True)
        self.assertContains(r, 'id="stock-dialog"')
        self.assertEqual(a_order.payments.count(), 1)

    def test_double_submit_with_the_same_key_makes_one_order_and_one_gateway_order(self):
        r1 = self.checkout(self.a, key="k1")
        r2 = self.checkout(self.a, key="k1")
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        self.assertEqual(r1["Location"], r2["Location"])

    def test_own_unpaid_order_does_not_block_a_new_try_and_is_replaced(self):
        self.checkout(self.a, key="k1")
        first = Order.objects.get()
        self.assertNotContains(self.a.get("/cart/"), "out of stock")
        r = self.checkout(self.a, key="k2")  # came back from the gateway and checked out again
        self.assertIn("/pay/mock/", r["Location"])
        first.refresh_from_db()
        self.assertEqual(first.payment_status, PaymentStatus.EXPIRED)
        self.assertEqual(Order.objects.filter(payment_status=PaymentStatus.PENDING).count(), 1)

    def test_checkout_page_carries_a_fresh_key(self):
        page = self.a.get("/checkout/")
        self.assertContains(page, 'name="checkout_key"')
        self.assertNotEqual(page.context["checkout_key"], self.a.get("/checkout/").context["checkout_key"])

    def test_same_webhook_twice_and_a_second_payment_are_safe(self):
        self.checkout(self.a)
        o = Order.objects.get()
        attempt = o.payments.get()
        body = payments.build_mock_event(attempt, "success")
        sig = payments.sign(body, settings.MOCK_WEBHOOK_SECRET)
        kw = dict(gateway_name="mock", body=body, signature=sig, secret=settings.MOCK_WEBHOOK_SECRET)
        self.assertEqual(payments.process_event(event_id="evt1", **kw), "paid")
        self.assertEqual(payments.process_event(event_id="evt1", **kw), "duplicate")
        self.assertEqual(payments.process_event(event_id="evt2", **kw), "already paid")
        # A separate second payment (another gateway order for the same order) is flagged for refund.
        other = PaymentAttempt.objects.create(order=o, gateway="mock", gateway_order_id="mock_order_2",
                                              amount_paise=attempt.amount_paise)
        body2 = payments.build_mock_event(other, "success")
        self.assertEqual(payments.process_event(event_id="evt3", body=body2, gateway_name="mock",
                                                signature=payments.sign(body2, settings.MOCK_WEBHOOK_SECRET),
                                                secret=settings.MOCK_WEBHOOK_SECRET), "duplicate payment: flagged")
        o.refresh_from_db()
        self.assertIn("second payment", o.review_reason)
        self.assertEqual(o.history.filter(to_status=OrderStatus.PAID).count(), 1)


@unittest.skipUnless(connection.vendor == "postgresql", "needs PostgreSQL row locks; run with DATABASE_URL set")
@override_settings(PAYMENT_GATEWAY="mock")
class TwoBuyersAtTheSameMoment(TransactionTestCase):
    """Stock 2, two customers order 2 each and press Pay at the same instant: exactly one order."""

    def test_only_one_order_is_created(self):
        w = make_world()
        StockBatch.objects.filter(variant=w["variant"]).update(quantity=2)
        clients = [buyer(f"r{i}@example.com", w["variant"]) for i in range(2)]
        gate = threading.Barrier(2)
        real = services._lock_and_check_stock

        def together(*a, **k):
            gate.wait(timeout=10)  # both requests reach the stock check together
            return real(*a, **k)

        results = []

        def go(c):
            try:
                results.append(c.post("/checkout/", CHECKOUT))
            finally:
                connection.close()

        with mock.patch.object(services, "_lock_and_check_stock", together):
            ts = [threading.Thread(target=go, args=(c,)) for c in clients]
            [t.start() for t in ts]
            [t.join(30) for t in ts]
        self.assertEqual(Order.objects.count(), 1)
        codes = sorted(r.status_code for r in results)
        self.assertEqual(codes, [200, 302])  # one goes to payment, the other sees "just sold out"
        self.assertContains([r for r in results if r.status_code == 200][0], "id=\"stock-dialog\"")


@override_settings(PAYMENT_GATEWAY="mock")
class OutOfStockScreens(TestCase):
    """What the customer sees, and how 'Update my cart' repairs it, at each step."""

    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]
        self.c = buyer("s@example.com", self.v, qty=3)

    def test_cart_shows_each_problem_and_guards_checkout(self):
        StockBatch.objects.filter(variant=self.v).update(quantity=2)
        page = self.c.get("/cart/")
        self.assertContains(page, "1 item needs your attention")
        self.assertContains(page, "only 2 left")
        self.assertContains(page, "Update my cart")
        self.assertContains(page, "disabled aria-disabled")
        StockBatch.objects.filter(variant=self.v).update(quantity=0)
        page = self.c.get("/cart/")
        self.assertContains(page, "Out of stock")
        self.assertContains(page, "disabled aria-disabled")

    def test_opening_checkout_rechecks_and_returns_to_the_cart(self):
        StockBatch.objects.filter(variant=self.v).update(quantity=0)
        r = self.c.get("/checkout/", follow=True)
        self.assertRedirects(r, "/cart/")
        self.assertContains(r, "Out of stock")

    def test_pay_pops_up_the_list_and_creates_nothing(self):
        StockBatch.objects.filter(variant=self.v).update(quantity=0)
        r = self.c.post("/checkout/", dict(CHECKOUT, checkout_key="x"))
        self.assertContains(r, 'id="stock-dialog"')
        self.assertContains(r, "Avakaya")
        self.assertContains(r, "Out of stock")
        self.assertEqual((Order.objects.count(), PaymentAttempt.objects.count()), (0, 0))

    def test_update_my_cart_reduces_short_items_and_removes_out_of_stock_ones(self):
        from catalog.models import Category, Product, Variant
        from orders.models import CartItem

        other = Variant.objects.create(product=Product.objects.create(category=self.w["category"], name="Gongura", slug="gongura"),
                                       label="250 g", weight_grams=250, sku="GON-250", price=300)
        batch = StockBatch.objects.create(variant=other, location=self.w["location"], batch_code="G1", quantity=5,
                                          best_before=timezone.localdate() + timedelta(days=30))
        self.c.post("/cart/add/", {"variant": other.id})
        StockBatch.objects.filter(pk=batch.pk).update(quantity=0)  # sold out after it was added
        StockBatch.objects.filter(variant=self.v).update(quantity=2)
        r = self.c.post("/cart/fix/", follow=True)
        self.assertContains(r, "reduced to 2")
        self.assertContains(r, "removed")
        self.assertEqual({(i.variant_id, i.quantity) for i in CartItem.objects.all()}, {(self.v.id, 2)})
        self.assertNotContains(r, "need your attention")
        self.assertContains(r, "Proceed to checkout")

    def test_pin_specific_availability_is_named(self):
        from catalog.models import ProductAvailability
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active"], is_available=False)
        page = self.c.get("/cart/")
        self.assertContains(page, "Not available for your PIN code")
        r = self.c.post("/checkout/", dict(CHECKOUT, checkout_key="y"))
        self.assertContains(r, 'id="stock-dialog"')
