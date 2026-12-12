"""Cart page: the +/- stepper, remove button and free-delivery bar."""
from django.test import TestCase

from orders.models import CartItem

from .factories import make_world


class CartPageTests(TestCase):
    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        self.item = CartItem.objects.get()

    def test_stepper_buttons_post_next_quantity(self):
        r = self.client.get("/cart/")
        self.assertContains(r, 'class="stepper"')
        self.assertContains(r, 'name="quantity" value="2"')
        self.assertContains(r, 'name="quantity" value="0"')  # minus button, disabled at 1
        self.assertEqual(r.context["totals"].lines[0].max_qty, 10)  # stock is 10
        self.client.post(f"/cart/item/{self.item.id}/", {"quantity": 2})
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 2)
        self.client.post(f"/cart/item/{self.item.id}/", {"quantity": 0})  # never drops below 1
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 1)

    def test_plus_disabled_at_stock_limit(self):
        self.client.post(f"/cart/item/{self.item.id}/", {"quantity": 10})
        r = self.client.get("/cart/")
        self.assertContains(r, 'title="Maximum for this item"')

    def test_free_delivery_progress(self):
        r = self.client.get("/cart/")
        fp = r.context["free_progress"]
        self.assertEqual(fp["percent"], 60)  # 300 of 500
        self.assertEqual(int(fp["gap"]), 200)
        self.assertContains(r, "more to get <strong>free delivery</strong>")
        self.client.post(f"/cart/item/{self.item.id}/", {"quantity": 2})
        self.assertContains(self.client.get("/cart/"), "You get <strong>free delivery</strong>")

    def test_remove_button(self):
        r = self.client.post(f"/cart/item/{self.item.id}/remove/", follow=True)
        self.assertFalse(CartItem.objects.exists())
        self.assertContains(r, "Your cart is empty")
