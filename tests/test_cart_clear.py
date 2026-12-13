"""The cart is emptied once an order is paid, and kept whenever payment does not succeed."""
from datetime import timedelta

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone

from orders import payments, services
from orders.models import CartItem, Order

from .factories import CHECKOUT, make_world, shopper


@override_settings(PAYMENT_GATEWAY="mock")
class CartClearedAfterPayment(TestCase):
    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        shopper(self.client).post("/checkout/", CHECKOUT)
        self.order = Order.objects.get()
        self.attempt = self.order.payments.get()

    def lines(self):
        return CartItem.objects.filter(cart__user=self.order.user).count()

    def webhook(self, outcome):
        body = payments.build_mock_event(self.attempt, outcome)
        return self.client.post("/webhooks/mock/", body, content_type="application/json",
                                headers={"X-Mock-Signature": payments.sign(body, settings.MOCK_WEBHOOK_SECRET),
                                         "X-Mock-Event-Id": f"evt_{outcome}"})

    def test_cart_is_kept_while_payment_is_pending(self):
        self.client.post(f"/pay/mock/{self.attempt.gateway_order_id}/", {"outcome": "nowebhook"})
        self.client.get(self.order.get_absolute_url())
        self.assertEqual(self.lines(), 1)

    def test_cart_is_kept_when_payment_fails_is_cancelled_or_expires(self):
        for outcome in ("fail", "cancel"):
            self.client.post(f"/pay/mock/{self.attempt.gateway_order_id}/", {"outcome": outcome})
            self.client.get(self.order.get_absolute_url())
            self.assertEqual(self.lines(), 1, outcome)
        Order.objects.filter(pk=self.order.pk).update(payment_expires_at=timezone.now() - timedelta(minutes=1))
        services.expire_stale_orders()
        self.client.get(self.order.get_absolute_url())
        self.assertEqual(self.lines(), 1)

    def test_cart_is_emptied_by_the_confirmed_payment(self):
        self.webhook("success")
        self.assertEqual(self.lines(), 0)

    def test_paying_through_the_gateway_page_empties_the_cart(self):
        self.client.post(f"/pay/mock/{self.attempt.gateway_order_id}/", {"outcome": "success"})
        self.assertEqual(self.lines(), 0)
        self.assertContains(self.client.get("/cart/"), "cart-empty")

    def test_order_page_empties_a_cart_refilled_before_the_page_opened(self):
        self.webhook("success")
        # The browser copy refills the cart with the same item, as if added before the order existed.
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        CartItem.objects.update(added_at=self.order.placed_at - timedelta(seconds=5))
        self.client.get(self.order.get_absolute_url())
        self.assertEqual(self.lines(), 0)

    def test_items_added_after_the_order_stay(self):
        self.webhook("success")
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        self.client.get(self.order.get_absolute_url())
        self.assertEqual(self.lines(), 1)

    def test_paid_order_page_clears_the_browser_copy_of_the_cart(self):
        self.webhook("success")
        self.assertContains(self.client.get(self.order.get_absolute_url()), "data-order-paid")
