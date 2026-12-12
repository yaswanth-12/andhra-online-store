"""A3.1-A3.6 and C4 criteria 5, 6, 7, 12."""
import datetime
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from catalog.models import ProductAvailability, StockBatch
from catalog.services import offers_for_variants, pin_info
from orders.models import CartItem

from .factories import make_world, shopper


class ServiceabilityTests(TestCase):
    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]

    def offer(self, code):
        return offers_for_variants([self.v], pin_info(code))[self.v.id]

    def test_no_pin_hides_price(self):
        o = offers_for_variants([self.v], pin_info(""))[self.v.id]
        self.assertFalse(o.available)
        self.assertIsNone(o.price)

    def test_active_pin_available(self):
        o = self.offer("500081")
        self.assertTrue(o.available)
        self.assertEqual(o.price, Decimal("300"))

    def test_coming_soon_inactive_and_unknown_not_orderable(self):
        for code in ("500072", "500008", "110001"):
            self.assertFalse(self.offer(code).available, code)

    def test_pin_exception_blocks_product(self):
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active"], is_available=False)
        o = self.offer("500081")
        self.assertFalse(o.available)
        self.assertIn("500081", o.reason)

    def test_group_rule_then_pin_rule_precedence(self):
        ProductAvailability.objects.create(product=self.w["product"], pin_group=self.w["group"], is_available=False)
        self.assertFalse(self.offer("500081").available)
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active"], is_available=True)
        self.assertTrue(self.offer("500081").available)

    def test_not_available_everywhere_needs_explicit_rule(self):
        p = self.w["product"]
        p.available_everywhere = False
        p.save()
        self.assertFalse(self.offer("500081").available)
        ProductAvailability.objects.create(product=p, pin_group=self.w["group"], is_available=True)
        self.assertTrue(self.offer("500081").available)

    def test_pin_price_override(self):
        ProductAvailability.objects.create(product=self.w["product"], variant=self.v, pin_group=self.w["vgroup"], price_override=Decimal("280"))
        self.assertEqual(self.offer("520010").price, Decimal("280"))
        self.assertEqual(self.offer("500081").price, Decimal("300"))

    def test_zero_stock_not_deliverable_everywhere(self):
        StockBatch.objects.update(quantity=0)
        self.assertFalse(self.offer("500081").available)
        self.assertFalse(self.offer("520010").available)

    def test_expired_stock_not_sold(self):
        StockBatch.objects.update(best_before=timezone.localdate() - datetime.timedelta(days=1))
        self.assertFalse(self.offer("500081").available)


class CartGateTests(TestCase):
    """C4 5 and 6: cannot be bypassed through a direct URL or cart changes."""

    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]

    def test_non_serviceable_pin_cannot_add(self):
        self.client.post("/pincode/", {"pincode": "500072"})
        self.client.post("/cart/add/", {"variant": self.v.id})
        self.assertFalse(CartItem.objects.exists())

    def test_no_pin_cannot_add(self):
        self.client.post("/cart/add/", {"variant": self.v.id})
        self.assertFalse(CartItem.objects.exists())

    def test_not_deliverable_product_direct_post_rejected(self):
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active"], is_available=False)
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.v.id})
        self.assertFalse(CartItem.objects.exists())

    def test_product_page_shows_label_and_disabled_button(self):
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active"], is_available=False)
        self.client.post("/pincode/", {"pincode": "500081"})
        r = self.client.get("/p/avakaya/")
        self.assertContains(r, "Not deliverable")
        self.assertContains(r, "not delivered to PIN code 500081")
        self.assertContains(r, 'data-buy-btn disabled')

    def test_cart_flags_items_after_pin_change_and_blocks_checkout(self):
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.v.id})
        self.assertEqual(CartItem.objects.count(), 1)
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active2"], is_available=False)
        self.client.post("/pincode/", {"pincode": "520010"})
        r = self.client.get("/cart/")
        self.assertContains(r, "Not available for your PIN code")
        self.assertEqual(CartItem.objects.count(), 1, "flagged, not silently removed")
        r = shopper(self.client).get("/checkout/")
        self.assertRedirects(r, "/cart/")

    def test_changing_pin_updates_prices(self):
        ProductAvailability.objects.create(product=self.w["product"], variant=self.v, pin_group=self.w["vgroup"], price_override=Decimal("280"))
        self.client.post("/pincode/", {"pincode": "500081"})
        self.assertContains(self.client.get("/shop/"), "₹300")
        self.client.post("/pincode/", {"pincode": "520010"})
        self.assertContains(self.client.get("/shop/"), "₹280")

    def test_available_filter_default_on_and_toggle(self):
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active"], is_available=False)
        self.client.post("/pincode/", {"pincode": "500081"})
        self.assertNotContains(self.client.get("/shop/"), "/p/avakaya/")
        r = self.client.get("/shop/?f=1&available=0")
        self.assertContains(r, "/p/avakaya/")
        self.assertContains(r, "Not deliverable")
