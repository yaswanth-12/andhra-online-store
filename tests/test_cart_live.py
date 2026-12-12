"""Add to cart and the − qty + steppers answer fetch() with JSON, and still work as plain form posts."""
from django.test import TestCase

from orders.models import CartItem

from .factories import make_world

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch", "HTTP_ACCEPT": "application/json"}


class LiveCartTests(TestCase):
    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]
        self.client.post("/pincode/", {"pincode": "500081"})

    def test_add_returns_json_with_stepper_and_count(self):
        r = self.client.post("/cart/add/", {"variant": self.v.id, "next": "/shop/"}, **AJAX)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual((d["quantity"], d["cart_count"]), (1, 1))
        self.assertIn('class="qty-pill"', d["html"])
        self.assertIn('data-step="plus"', d["html"])
        # no flash message is left behind for the next page
        self.assertNotContains(self.client.get("/shop/"), "to your cart.")

    def test_stepper_plus_minus_and_remove_at_one(self):
        self.client.post("/cart/add/", {"variant": self.v.id}, **AJAX)
        item = CartItem.objects.get()
        d = self.client.post(f"/cart/item/{item.id}/", {"quantity": 2}, **AJAX).json()
        self.assertEqual((d["quantity"], d["cart_count"]), (2, 2))
        d = self.client.post(f"/cart/item/{item.id}/", {"quantity": 50}, **AJAX).json()
        self.assertEqual(d["quantity"], 10)  # capped at stock
        self.assertIn('title="Maximum for this item"', d["html"])
        d = self.client.post(f"/cart/item/{item.id}/remove/", **AJAX).json()
        self.assertEqual((d["quantity"], d["cart_count"]), (0, 0))
        self.assertIn('data-step="add"', d["html"])
        self.assertFalse(CartItem.objects.exists())

    def test_detail_widget_has_no_add_form(self):
        d = self.client.post("/cart/add/", {"variant": self.v.id, "widget": "detail"}, **AJAX).json()
        self.assertIn('form="cart-step-form"', d["html"])
        d = self.client.get(f"/cart/widget/?variant={self.v.id}&widget=detail", **AJAX).json()
        self.assertEqual(d["quantity"], 1)

    def test_not_deliverable_returns_error(self):
        self.client.post("/pincode/", {"pincode": "500072"})
        r = self.client.post("/cart/add/", {"variant": self.v.id}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])

    def test_without_js_posts_return_to_the_same_page(self):
        r = self.client.post("/cart/add/", {"variant": self.v.id, "next": "/shop/?q=avakaya"})
        self.assertRedirects(r, "/shop/?q=avakaya", fetch_redirect_response=False)
        item = CartItem.objects.get()
        r = self.client.post(f"/cart/item/{item.id}/", {"quantity": 3, "next": "/shop/"})
        self.assertRedirects(r, "/shop/", fetch_redirect_response=False)
        r = self.client.post(f"/cart/item/{item.id}/remove/", {"next": "/p/avakaya/"})
        self.assertRedirects(r, "/p/avakaya/", fetch_redirect_response=False)

    def test_cards_and_product_page_show_stepper_when_in_cart(self):
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 2})
        self.assertContains(self.client.get("/shop/"), 'class="qty-pill"')
        r = self.client.get("/p/avakaya/")
        self.assertContains(r, 'buy-row in-cart')
        self.assertContains(r, 'id="cart-step-form"')
