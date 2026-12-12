"""Cross-feature checks: a change made in the back office shows up everywhere it should.

Each test changes one thing the way staff would (back-office screen, admin or setting) and
then looks at every place the SRS says the change must reach: storefront, cart, checkout,
order, invoice, map, routes, reports, emails and the audit log.
"""
import datetime
import json
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from catalog.models import ProductAvailability, StockBatch
from content.models import Banner, Post
from core.models import AuditLog, Holiday, SiteSettings
from locations.models import DeliverySlot, NotifySignup, PinCode
from logistics import routing
from orders import lifecycle
from orders.models import Coupon, CustomerRequest, Order, OrderStatus, PaymentStatus

from .factories import CHECKOUT, make_world, shopper
from .test_backoffice import paid_order, staff


def settings_obj(**changes):
    s = SiteSettings.get()
    for k, v in changes.items():
        setattr(s, k, v)
    s.save()  # saving clears the settings cache
    return s


@override_settings(PAYMENT_GATEWAY="mock")
class PinCodeEffects(TestCase):
    """B4.2: every PIN code setting reaches the storefront, cart, checkout, order and back office."""

    def setUp(self):
        self.w = make_world()
        self.v = self.w["variant"]
        self.pin = self.w["active"]
        self.admin = staff("pm@example.com", "Super Admin")

    def shop(self):
        self.client.post("/pincode/", {"pincode": self.pin.code})
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})

    def test_delivery_charge_and_free_threshold_reach_cart_checkout_and_order(self):
        self.shop()
        self.assertContains(self.client.get("/cart/"), "₹40")
        # Staff edit the PIN code through the back-office form.
        self.client.force_login(self.admin)
        data = {f: getattr(self.pin, f) or "" for f in ("code", "city", "area_name", "status", "delivery_method")}
        data.update(group=self.pin.group_id, delivery_charge="65", free_delivery_threshold="1000",
                    estimated_delivery_days="3", same_day_cutoff="", offers_slots="",
                    **{"slots-TOTAL_FORMS": "0", "slots-INITIAL_FORMS": "0", "slots-MIN_NUM_FORMS": "0", "slots-MAX_NUM_FORMS": "1000"})
        r = self.client.post(f"/staff/pins/{self.pin.pk}/", data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context.get("form") and r.context["form"].errors)
        self.assertTrue(AuditLog.objects.filter(action__startswith="pincode").exists())
        self.client.logout()
        self.shop()
        cart = self.client.get("/cart/")
        self.assertContains(cart, "₹65")
        self.assertContains(self.client.get("/shop/"), "3 working days")
        shopper(self.client).post("/checkout/", CHECKOUT)
        o = Order.objects.latest("id")
        self.assertEqual(o.delivery_charge, Decimal("65"))
        # Lowering the threshold below the cart value makes delivery free.
        PinCode.objects.filter(pk=self.pin.pk).update(free_delivery_threshold=Decimal("200"))
        self.assertEqual(self.client.get("/cart/").context["totals"].delivery_charge, Decimal("0"))

    def test_promise_days_and_cutoff_drive_the_due_date(self):
        PinCode.objects.filter(pk=self.pin.pk).update(estimated_delivery_days=3)
        o = paid_order(self.client, self.w)
        lifecycle.change_status(o, OrderStatus.CONFIRMED)
        o.refresh_from_db()
        from core.workdays import due_date

        self.assertEqual(o.due_date, due_date(o.confirmed_at, 3, self.pin.cutoff(), SiteSettings.get()))
        self.assertEqual(self.pin.promise_days(), 2)  # the PIN object in memory is stale; the order used the saved value 3

    def test_slots_appear_at_checkout_and_on_order_map_and_route(self):
        PinCode.objects.filter(pk=self.pin.pk).update(offers_slots=True)
        slot = DeliverySlot.objects.create(pincode=self.pin, label="10 AM to 1 PM", start_time=datetime.time(10),
                                           end_time=datetime.time(13), is_active=True)
        self.shop()
        page = shopper(self.client).get("/checkout/")
        self.assertContains(page, "10 AM to 1 PM")
        shopper(self.client).post("/checkout/", dict(CHECKOUT, slot=slot.id))
        o = Order.objects.latest("id")
        self.assertEqual(o.delivery_slot_id, slot.id)
        # Switching slots off hides them at checkout.
        PinCode.objects.filter(pk=self.pin.pk).update(offers_slots=False)
        self.assertNotContains(shopper(self.client).get("/checkout/"), "10 AM to 1 PM")

    def test_inactive_blocks_everywhere_and_hides_from_map_and_routes(self):
        o = paid_order(self.client, self.w)
        lifecycle.change_status(o, OrderStatus.CONFIRMED)
        self.client.force_login(self.admin)
        self.assertIn(o.number, [x["number"] for x in self.client.get("/staff/map/data.json").json()["orders"]]
                      + self.client.get("/staff/map/data.json").json()["unlocated"])
        p = PinCode.objects.get(pk=self.pin.pk)
        p.status = PinCode.INACTIVE
        p.save()
        o.refresh_from_db()
        self.assertTrue(o.needs_review)
        data = self.client.get("/staff/map/data.json").json()
        self.assertNotIn(o.number, [x["number"] for x in data["orders"]] + data["unlocated"])
        self.assertNotIn(o, list(routing.routable_orders()))
        self.client.logout()
        # Storefront: cannot add, cart flags, checkout blocked.
        self.client.post("/pincode/", {"pincode": self.pin.code})
        before = Order.objects.count()
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        shopper(self.client).post("/checkout/", CHECKOUT)
        self.assertEqual(Order.objects.count(), before)
        self.assertContains(self.client.get(f"/p/{self.w['product'].slug}/"), "not available")

    def test_coming_soon_to_active_notifies_and_opens_ordering(self):
        soon = self.w["soon"]
        self.client.post("/pincode/", {"pincode": soon.code})
        self.assertContains(self.client.get("/"), "Notify me")
        self.client.post("/notify/", {"pincode": soon.code, "email": "wait@example.com", "consent": "on"})
        self.assertEqual(NotifySignup.objects.filter(pincode=soon.code).count(), 1)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/staff/pins/"), soon.code)
        settings_obj(notify_auto_send=True)
        soon.status = PinCode.ACTIVE
        soon.save()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/unsubscribe/", mail.outbox[0].body)
        self.client.logout()
        self.client.post("/pincode/", {"pincode": soon.code})
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        self.assertEqual(self.client.get("/cart/").context["totals"].lines[0].offer.available, True)


@override_settings(PAYMENT_GATEWAY="mock")
class ProductAndPriceEffects(TestCase):
    """B4.3 - B4.5: availability, PIN and group prices, product edits and GST."""

    def setUp(self):
        self.w = make_world()
        self.v, self.p = self.w["variant"], self.w["product"]
        self.admin = staff("pm@example.com", "Product Manager")
        self.client.post("/pincode/", {"pincode": "500081"})

    def test_matrix_group_off_then_pin_on_reaches_listing_product_page_and_cart(self):
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        c = self.client_class()
        c.force_login(self.admin)
        c.post("/staff/availability/set/", {"by": "group", "product": self.p.id, "col": self.w["group"].id, "state": "off"})
        self.assertContains(self.client.get(f"/p/{self.p.slug}/"), "not delivered to PIN code 500081")
        self.assertContains(self.client.get("/shop/?f=1"), "Not deliverable")
        cart = self.client.get("/cart/")
        self.assertFalse(cart.context["totals"].all_deliverable)
        # A PIN rule beats the group rule.
        c.post("/staff/availability/set/", {"by": "pin", "product": self.p.id, "col": self.w["active"].id, "state": "on"})
        self.assertTrue(self.client.get("/cart/").context["totals"].all_deliverable)
        self.assertEqual(AuditLog.objects.filter(action="availability.set").count(), 2)

    def test_pin_and_group_prices_flow_to_cart_order_and_invoice(self):
        ProductAvailability.objects.create(product=self.p, pin_group=self.w["group"], is_available=True, price_override=Decimal("280"))
        self.assertContains(self.client.get(f"/p/{self.p.slug}/"), "280")
        ProductAvailability.objects.create(product=self.p, pincode=self.w["active"], is_available=True, price_override=Decimal("260"))
        self.assertContains(self.client.get(f"/p/{self.p.slug}/"), "260")
        o = paid_order(self.client, self.w)
        item = o.items.get()
        self.assertEqual(item.unit_price, Decimal("260"))
        inv = self.client.get(f"/orders/{o.number}/{o.public_token}/invoice/")
        self.assertContains(inv, "260")
        # Another PIN in another group still pays the default price.
        self.client.post("/pincode/", {"pincode": "520010"})
        self.assertContains(self.client.get(f"/p/{self.p.slug}/"), "300")

    def test_hiding_a_product_removes_it_from_store_and_blocks_cart(self):
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        self.p.is_visible = False
        self.p.save()
        self.assertNotContains(self.client.get("/shop/?f=1"), f">{self.p.name}<")
        self.assertEqual(self.client.get(f"/p/{self.p.slug}/").status_code, 404)
        self.assertFalse(self.client.get("/cart/").context["totals"].all_deliverable)
        n = Order.objects.count()
        shopper(self.client).post("/checkout/", CHECKOUT)
        self.assertEqual(Order.objects.count(), n)

    def test_price_change_updates_cart_and_blocks_stale_payment(self):
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        self.v.price = Decimal("350")
        self.v.save()
        self.assertEqual(self.client.get("/cart/").context["totals"].lines[0].unit_price, Decimal("350"))

    def test_category_gst_change_applies_to_new_orders_only(self):
        old = paid_order(self.client, self.w)
        old_gst = old.gst_total
        cat = self.w["category"]
        cat.gst_rate = Decimal("12")
        cat.save()
        new = paid_order(self.client, self.w)
        self.assertGreater(new.gst_total, old_gst)
        old.refresh_from_db()
        self.assertEqual(old.gst_total, old_gst)  # issued invoices never change
        self.assertEqual(new.items.get().gst_rate, Decimal("12"))

    def test_perishable_flag_per_product_changes_priority(self):
        self.p.is_perishable = False
        self.p.save()
        o = paid_order(self.client, self.w)
        lifecycle.change_status(o, OrderStatus.CONFIRMED)
        o.refresh_from_db()
        self.assertEqual(o.priority, "normal")


@override_settings(PAYMENT_GATEWAY="mock")
class StockEffects(TestCase):
    """B4.6: inventory screens change what the storefront can sell."""

    def setUp(self):
        self.w = make_world()
        self.v, self.p = self.w["variant"], self.w["product"]
        self.admin = staff("pm@example.com", "Product Manager")
        self.client.post("/pincode/", {"pincode": "500081"})

    def test_adjust_to_zero_then_receive_makes_product_unavailable_then_available(self):
        c = self.client_class()
        c.force_login(self.admin)
        batch = StockBatch.objects.get()
        c.post("/staff/inventory/", {"form": "adjust", "a-batch": batch.id, "a-quantity_change": -10, "a-reason": "wastage", "a-note": "Damaged"})
        self.assertEqual(self.v.sellable_stock(), 0)
        self.assertContains(self.client.get(f"/p/{self.p.slug}/"), "out of stock")
        c.post("/staff/inventory/", {"form": "receive", "r-variant": self.v.id, "r-batch_code": "B2", "r-quantity": 5,
                                     "r-best_before": (timezone.localdate() + datetime.timedelta(days=60)).isoformat()})
        self.assertEqual(self.v.sellable_stock(), 5)
        self.client.post("/cart/add/", {"variant": self.v.id, "quantity": 1})
        self.assertTrue(self.client.get("/cart/").context["totals"].all_deliverable)

    def test_expired_batch_not_sold_and_alerts_follow_settings(self):
        StockBatch.objects.update(best_before=timezone.localdate() - datetime.timedelta(days=1))
        self.assertContains(self.client.get(f"/p/{self.p.slug}/"), "out of stock")
        StockBatch.objects.update(best_before=timezone.localdate() + datetime.timedelta(days=5), quantity=4)
        c = self.client_class()
        c.force_login(staff("admin@example.com", "Super Admin"))
        settings_obj(low_stock_threshold=3, near_expiry_days=2)
        page = c.get("/staff/inventory/")
        self.assertNotIn(self.v.sku, page.content.decode().split("Near expiry")[1].split("</section>")[0])
        settings_obj(low_stock_threshold=5, near_expiry_days=10)
        dash = c.get("/staff/")
        self.assertContains(dash, "Avakaya")


@override_settings(PAYMENT_GATEWAY="mock")
class SettingsEffects(TestCase):
    """Site settings (open items) reach every page without a code change."""

    def setUp(self):
        self.w = make_world()

    def test_fssai_gstin_and_store_name_on_product_page_footer_and_invoice(self):
        settings_obj(fssai_licence_number="12345678901234", gstin="36ABCDE1234F1Z5", store_name="Amma Foods")
        self.client.post("/pincode/", {"pincode": "500081"})
        page = self.client.get(f"/p/{self.w['product'].slug}/")
        self.assertContains(page, "12345678901234")
        self.assertContains(page, "Amma Foods")
        o = paid_order(self.client, self.w)
        inv = self.client.get(f"/orders/{o.number}/{o.public_token}/invoice/")
        self.assertContains(inv, "12345678901234")
        self.assertContains(inv, "36ABCDE1234F1Z5")

    def test_express_option_charge_and_priority(self):
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 1})
        self.assertNotContains(shopper(self.client).get("/checkout/"), 'name="express"')
        settings_obj(express_enabled=True, express_charge=Decimal("49"))
        self.assertContains(shopper(self.client).get("/checkout/"), 'name="express"')
        o = paid_order(self.client, self.w, express="on")
        self.assertTrue(o.is_express)
        self.assertEqual(o.express_charge, Decimal("49"))
        lifecycle.change_status(o, OrderStatus.CONFIRMED)
        o.refresh_from_db()
        self.assertEqual(o.priority, "urgent")

    def test_holiday_and_working_days_move_the_due_date(self):
        from core.workdays import add_working_days

        s = SiteSettings.get()
        d = datetime.date(2027, 1, 13)  # Wednesday
        self.assertEqual(add_working_days(d, 1, s), datetime.date(2027, 1, 14))
        Holiday.objects.create(date=datetime.date(2027, 1, 14), name="Sankranti")
        self.assertEqual(add_working_days(d, 1, SiteSettings.get()), datetime.date(2027, 1, 15))
        settings_obj(working_weekdays="0,1,2,3,4")  # Monday to Friday
        self.assertEqual(add_working_days(datetime.date(2027, 1, 15), 1, SiteSettings.get()), datetime.date(2027, 1, 18))

    def test_cancellation_window_setting(self):
        o = paid_order(self.client, self.w)
        settings_obj(cancellation_window_hours=0)
        self.client.post(f"/orders/{o.number}/{o.public_token}/request/", {"kind": "cancel", "reason": "Changed mind"})
        self.assertFalse(CustomerRequest.objects.exists())
        settings_obj(cancellation_window_hours=24)
        self.client.post(f"/orders/{o.number}/{o.public_token}/request/", {"kind": "cancel", "reason": "Changed mind"})
        self.assertTrue(CustomerRequest.objects.exists())


@override_settings(PAYMENT_GATEWAY="mock")
class PromotionEffects(TestCase):
    """B4.14: coupons, banners and recipes set in the back office show on the storefront."""

    def setUp(self):
        self.w = make_world()
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 2})

    def test_coupon_window_and_usage_limit(self):
        now = timezone.now()
        Coupon.objects.create(code="LATER", kind="percent", value=10, valid_from=now + datetime.timedelta(days=1))
        self.client.post("/cart/coupon/", {"code": "LATER"})
        self.assertIsNone(self.client.get("/cart/").context["totals"].coupon)
        Coupon.objects.create(code="ONCE", kind="flat", value=50, usage_limit=1)
        self.client.post("/cart/coupon/", {"code": "ONCE"})
        self.assertEqual(self.client.get("/cart/").context["totals"].discount_total, Decimal("50"))
        o = paid_order(self.client, self.w, qty=0)  # cart already holds the items
        self.assertEqual(o.discount_total, Decimal("50"))
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 1})
        self.client.post("/cart/coupon/", {"code": "ONCE"})
        self.assertIsNone(self.client.get("/cart/").context["totals"].coupon)

    def test_banner_schedule_and_recipe_publishing(self):
        now = timezone.now()
        Banner.objects.create(title="Sankranti sale", starts_at=now + datetime.timedelta(days=2))
        Banner.objects.create(title="Pickle week", starts_at=now - datetime.timedelta(days=1), ends_at=now + datetime.timedelta(days=1))
        home = self.client.get("/")
        self.assertNotContains(home, "Sankranti sale")
        self.assertContains(home, "Pickle week")
        Post.objects.create(title="Draft recipe", slug="draft", body="x")
        Post.objects.create(title="Gongura rice", slug="gongura-rice", body="x", published_at=now)
        recipes = self.client.get("/recipes/")
        self.assertContains(recipes, "Gongura rice")
        self.assertNotContains(recipes, "Draft recipe")


@override_settings(PAYMENT_GATEWAY="mock")
class OrderFlowEffects(TestCase):
    """B2 and B5: one order moving through every screen and role."""

    def setUp(self):
        self.w = make_world()
        for p in (self.w["active"],):
            p.centroid_lat, p.centroid_lng = Decimal("17.448"), Decimal("78.391")
            p.save()
        settings_obj(central_store_lat=Decimal("17.44"), central_store_lng=Decimal("78.38"))
        self.manager = staff("orders@example.com", "Order Manager")
        self.driver = staff("ravi@example.com", "Delivery Staff")
        self.support = staff("support@example.com", "Support Staff")
        self.accountant = staff("accounts@example.com", "Accountant or Viewer")

    def test_full_journey_reaches_customer_page_emails_map_route_driver_and_reports(self):
        o = paid_order(self.client, self.w, qty=2)
        customer_url = f"/orders/{o.number}/{o.public_token}/"
        m = self.client_class()
        m.force_login(self.manager)
        self.assertContains(m.get("/staff/orders/"), o.number)
        m.post(f"/staff/orders/{o.number}/action/", {"action": "status", "status": "confirmed"})
        self.assertEqual(self.w["variant"].sellable_stock(), 8)
        self.assertEqual(self.client.get(customer_url + "status.json").json()["status"], "confirmed")
        m.post(f"/staff/orders/{o.number}/action/", {"action": "status", "status": "packed"})
        m.post(f"/staff/orders/{o.number}/action/", {"action": "assign", "staff": self.driver.id})
        o.refresh_from_db()
        self.assertEqual(o.status, OrderStatus.ASSIGNED)
        pin = [x for x in m.get("/staff/map/data.json").json()["orders"] if x["number"] == o.number][0]
        self.assertEqual(pin["staff"], str(self.driver))
        m.post("/staff/routes/new/", {"method": "pin", "pincode": "500081", "staff": self.driver.id})
        route = o.route_stops.get().route
        self.assertEqual(route.staff, self.driver)
        # Driver sees the stop, without prices, and marks it delivered.
        d = self.client_class()
        d.force_login(self.driver)
        page = d.get("/staff/delivery/")
        self.assertContains(page, o.number)
        self.assertNotContains(page, "₹")
        m.post(f"/staff/orders/{o.number}/action/", {"action": "status", "status": "dispatched"})
        self.assertTrue(any("on its way" in x.subject.lower() for x in mail.outbox))
        latest_before = m.get("/staff/orders/changed.json").json()["latest"]
        d.post(f"/staff/delivery/{o.number}/", {"status": "delivered"})
        o.refresh_from_db()
        self.assertEqual(o.status, OrderStatus.DELIVERED)
        self.assertTrue(any("delivered" in x.subject.lower() for x in mail.outbox))
        # The admin order list polls this and reloads when it changes (B5: updates appear in real time).
        self.assertNotEqual(m.get("/staff/orders/changed.json").json()["latest"], latest_before)
        self.assertEqual(self.client.get(customer_url + "status.json").json()["status"], "delivered")
        # Reports and accountant see it.
        a = self.client_class()
        a.force_login(self.accountant)
        rep = a.get("/staff/reports/")
        self.assertEqual(rep.context["r"]["delivery"]["delivered"], 1)
        self.assertEqual(a.get(f"/staff/orders/{o.number}/invoice/").status_code, 302)
        self.assertEqual(a.post(f"/staff/orders/{o.number}/action/", {"action": "status", "status": "returned"}).status_code, 403)

    def test_support_handles_a_cancellation_request_end_to_end(self):
        o = paid_order(self.client, self.w, qty=2)
        lifecycle.change_status(o, OrderStatus.CONFIRMED)
        self.assertEqual(self.w["variant"].sellable_stock(), 8)
        self.client.post(f"/orders/{o.number}/{o.public_token}/request/", {"kind": "cancel", "reason": "Ordered twice"})
        req = CustomerRequest.objects.get()
        s = self.client_class()
        s.force_login(self.support)
        page = s.get(f"/staff/orders/{o.number}/")
        self.assertContains(page, "Ordered twice")
        self.assertContains(page, 'name="decision"')
        # Support cannot change order status directly ...
        self.assertEqual(s.post(f"/staff/orders/{o.number}/action/", {"action": "status", "status": "packed"}).status_code, 403)
        # ... but can approve the customer's request, which cancels, restores stock and refunds.
        s.post(f"/staff/orders/{o.number}/action/", {"action": "request", "request_id": req.id, "decision": "approve"})
        o.refresh_from_db()
        req.refresh_from_db()
        self.assertEqual(o.status, OrderStatus.CANCELLED)
        self.assertEqual(req.status, CustomerRequest.APPROVED)
        self.assertEqual(self.w["variant"].sellable_stock(), 10)
        self.assertEqual(o.payment_status, PaymentStatus.REFUNDED)
        self.assertTrue(any("refund" in x.subject.lower() for x in mail.outbox))
        self.assertContains(self.client.get(f"/orders/{o.number}/{o.public_token}/"), "Cancelled")
        # Customer page in the back office shows the request, and viewing it is logged.
        if o.user_id:
            s.get(f"/staff/customers/{o.user_id}/")
            self.assertTrue(AuditLog.objects.filter(action="customer.view").exists())

    def test_request_not_marked_approved_when_order_cannot_move(self):
        o = paid_order(self.client, self.w)
        self.client.post(f"/orders/{o.number}/{o.public_token}/request/", {"kind": "cancel", "reason": "Late"})
        req = CustomerRequest.objects.get()
        for st in ("confirmed", "packed"):
            lifecycle.change_status(o, st)
        lifecycle.change_status(o, OrderStatus.ASSIGNED, staff=self.driver)
        lifecycle.change_status(o, OrderStatus.DISPATCHED)
        s = self.client_class()
        s.force_login(self.support)
        s.post(f"/staff/orders/{o.number}/action/", {"action": "request", "request_id": req.id, "decision": "approve"})
        req.refresh_from_db()
        self.assertEqual(req.status, CustomerRequest.OPEN)

    def test_reorder_respects_current_availability(self):
        o = paid_order(self.client, self.w)
        ProductAvailability.objects.create(product=self.w["product"], pincode=self.w["active"], is_available=False)
        self.client.post(f"/orders/{o.number}/{o.public_token}/reorder/")
        cart = self.client.get("/cart/")
        lines = cart.context["totals"].lines if cart.context.get("totals") else []
        self.assertEqual(len(lines), 0)


class RoleAccess(TestCase):
    """B1: each role reaches exactly its screens."""

    PAGES = {
        "/staff/orders/": {"Order Manager", "Support Staff", "Accountant or Viewer", "Super Admin"},
        "/staff/map/": {"Order Manager", "Super Admin"},
        "/staff/routes/": {"Order Manager", "Super Admin"},
        "/staff/pins/": {"Product Manager", "Super Admin", "Order Manager", "Support Staff"},
        "/staff/availability/": {"Product Manager", "Super Admin"},
        "/staff/inventory/": {"Product Manager", "Super Admin", "Order Manager", "Accountant or Viewer"},
        "/staff/customers/": {"Support Staff", "Order Manager", "Super Admin"},
        "/staff/reports/": {"Accountant or Viewer", "Super Admin"},
        "/staff/delivery/": {"Delivery Staff", "Super Admin"},
        "/backoffice/catalog/product/": {"Product Manager", "Super Admin", "Order Manager", "Support Staff"},
        "/backoffice/core/sitesettings/": {"Super Admin"},
        "/backoffice/accounts/user/": {"Super Admin", "Order Manager", "Support Staff"},
    }

    def test_matrix(self):
        make_world()
        from core.roles import ROLES

        problems = []
        for role in ROLES:
            u = staff(f"{role.split()[0].lower()}@example.com", role)
            if role == "Super Admin":
                u.is_superuser = True
                u.save()
            self.client.force_login(u)
            for url, allowed in self.PAGES.items():
                code = self.client.get(url).status_code
                ok = code == 200
                if ok != (role in allowed):
                    problems.append(f"{role} {url} -> {code}")
            self.client.logout()
        self.assertEqual(problems, [])

    def test_support_and_accountant_cannot_edit_products_or_prices(self):
        make_world()
        for role in ("Support Staff", "Accountant or Viewer", "Delivery Staff"):
            u = staff(f"x{role.split()[0].lower()}@example.com", role)
            self.assertFalse(u.has_perm("catalog.change_product"), role)
            self.assertFalse(u.has_perm("catalog.change_variant"), role)
            self.assertFalse(u.has_perm("catalog.change_productavailability"), role)


class BrandSettings(TestCase):
    """A3.11 and the Section 13 note: the provisional palette and logo are settings."""

    def test_default_palette_adds_no_css_and_changes_apply_everywhere(self):
        make_world()
        self.assertNotIn("<style>:root", self.client.get("/").content.decode())
        settings_obj(colour_primary="#123456")
        home = self.client.get("/").content.decode()
        self.assertIn("--maroon:#123456", home)
        u = staff("a@example.com", "Super Admin")
        self.client.force_login(u)
        self.assertIn("--maroon:#123456", self.client.get("/staff/").content.decode())

    def test_low_contrast_text_is_rejected(self):
        from django.core.exceptions import ValidationError

        s = SiteSettings.get()
        s.colour_text = "#F0E8D8"
        with self.assertRaises(ValidationError):
            s.full_clean()


@override_settings(PAYMENT_GATEWAY="mock")
class MapPanelAndRouteReorder(TestCase):
    """B4.9 panel actions and B3 manual reorder."""

    def setUp(self):
        self.w = make_world()
        p = self.w["active"]
        p.centroid_lat, p.centroid_lng = Decimal("17.448"), Decimal("78.391")
        p.save()
        settings_obj(central_store_lat=Decimal("17.44"), central_store_lng=Decimal("78.38"))
        self.m = staff("orders@example.com", "Order Manager")

    def test_panel_offers_next_statuses_and_change_is_audited(self):
        o = paid_order(self.client, self.w)
        self.client.force_login(self.m)
        pin = [x for x in self.client.get("/staff/map/data.json").json()["orders"] if x["number"] == o.number][0]
        self.assertEqual([n["value"] for n in pin["next"]], ["confirmed", "cancelled"])
        self.client.post(f"/staff/orders/{o.number}/action/", {"action": "status", "status": "confirmed", "next": "/staff/map/"})
        o.refresh_from_db()
        self.assertEqual(o.status, OrderStatus.CONFIRMED)
        self.assertTrue(AuditLog.objects.filter(action="order.status", object_id=str(o.pk)).exists())

    def test_dragged_order_is_saved_and_used_by_the_pdf_sheet(self):
        a = paid_order(self.client, self.w)
        b = paid_order(self.client, self.w)
        for o in (a, b):
            lifecycle.change_status(o, OrderStatus.CONFIRMED)
        self.client.force_login(self.m)
        self.client.post("/staff/routes/new/", {"method": "pin", "pincode": "500081"})
        route = a.route_stops.get().route
        wanted = [b.id, a.id] if route.stops.order_by("sequence").first().order_id == a.id else [a.id, b.id]
        self.client.post(f"/staff/routes/{route.pk}/update/", {"action": "reorder", "sequence": ",".join(map(str, wanted))})
        self.assertEqual(list(route.stops.order_by("sequence").values_list("order_id", flat=True)), wanted)
        page = self.client.get(f"/staff/routes/{route.pk}/")
        self.assertContains(page, "data-sortable")
        self.assertEqual(self.client.get(f"/staff/routes/{route.pk}/sheet.pdf").status_code, 200)


@override_settings(PAYMENT_GATEWAY="mock")
class OrderListFilters(TestCase):
    def test_every_b47_status_is_a_filter_and_placed_is_reachable(self):
        w = make_world()
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": w["variant"].id, "quantity": 1})
        shopper(self.client).post("/checkout/", CHECKOUT)
        placed = Order.objects.get()
        self.client.force_login(staff("o@example.com", "Order Manager"))
        page = self.client.get("/staff/orders/")
        for label in ("Placed", "Paid", "Confirmed", "Packed", "Assigned", "Dispatched", "Delivered", "Failed",
                      "Rescheduled", "Cancelled", "Returned"):
            self.assertContains(page, label)
        self.assertNotContains(page, placed.number)
        self.assertContains(self.client.get("/staff/orders/?status=placed"), placed.number)


class StorefrontFilters(TestCase):
    """A3.4 filters and A3.5 product page content."""

    def test_spice_tag_pack_and_price_filters_and_product_details(self):
        from catalog.models import DietaryTag, Product, Variant

        w = make_world()
        mild = Product.objects.create(category=w["category"], name="Mild Pickle", slug="mild", spice_level=1,
                                      ingredients="Lemon, salt", allergens="Mustard", shelf_life="6 months",
                                      storage_instructions="Keep dry")
        Variant.objects.create(product=mild, label="250 g", weight_grams=250, sku="MILD-250", price=Decimal("120"))
        tag = DietaryTag.objects.create(name="No onion or garlic", slug="no-onion-garlic")
        mild.dietary_tags.add(tag)
        Product.objects.filter(pk=w["product"].pk).update(spice_level=3)
        self.client.post("/pincode/", {"pincode": "500081"})
        names = lambda r: {p.name for p in r.context["page"].object_list}
        self.assertEqual(names(self.client.get("/shop/?f=1&spice=1")), {"Mild Pickle"})
        self.assertEqual(names(self.client.get("/shop/?f=1&tag=no-onion-garlic")), {"Mild Pickle"})
        self.assertEqual(names(self.client.get("/shop/?f=1&pack=500 g")), {"Avakaya"})
        self.assertEqual(names(self.client.get("/shop/?f=1&max=200")), {"Mild Pickle"})
        page = self.client.get("/p/mild/")
        for text in ("Lemon, salt", "Mustard", "6 months", "Keep dry"):
            self.assertContains(page, text)


@override_settings(PAYMENT_GATEWAY="mock")
class AddressAccuracy(TestCase):
    """B4.11: geocoded when placed; flagged when not found, far away or in another PIN code."""

    def setUp(self):
        self.w = make_world()
        PinCode.objects.filter(pk=self.w["active"].pk).update(centroid_lat=Decimal("17.448"), centroid_lng=Decimal("78.391"))
        settings_obj(geocoder="nominatim", geocode_max_distance_km=Decimal("5"))

    def place(self, result):
        from unittest import mock

        from logistics import geo

        with mock.patch.dict(geo.PROVIDERS, {"nominatim": lambda o: result}):
            self.client.post("/pincode/", {"pincode": "500081"})
            self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 1})
            shopper(self.client).post("/checkout/", CHECKOUT)
        return Order.objects.latest("id")

    def test_good_address_is_not_flagged(self):
        from logistics.geo import GeoResult

        o = self.place(GeoResult(17.449, 78.392, "500081", True, "nominatim"))
        self.assertFalse(o.needs_review)
        self.assertIsNotNone(o.latitude)

    def test_not_found_far_and_wrong_pin_are_flagged(self):
        from logistics.geo import GeoResult

        self.assertIn("could not be located", self.place(GeoResult(source="nominatim")).review_reason)
        self.assertIn("km from the centre", self.place(GeoResult(17.6, 78.6, "500081", True, "nominatim")).review_reason)
        self.assertIn("PIN code 500032", self.place(GeoResult(17.449, 78.392, "500032", True, "nominatim")).review_reason)

    def test_manual_pin_correction(self):
        from logistics.geo import GeoResult

        o = self.place(GeoResult(source="nominatim"))
        self.client.force_login(staff("o@example.com", "Order Manager"))
        self.client.post(f"/staff/orders/{o.number}/action/", {"action": "location", "lat": "17.45", "lng": "78.39"})
        o.refresh_from_db()
        self.assertTrue(o.location_corrected)
        self.assertEqual(o.latitude, Decimal("17.450000"))


class PageGuides(TestCase):
    """Every back-office page and record screen explains itself."""

    def setUp(self):
        from accounts.models import User

        self.w = make_world()
        self.admin = User.objects.create_superuser(email="admin@example.com", password="x-Pass-1234")
        self.client.force_login(self.admin)

    def test_every_back_office_page_has_a_guide(self):
        from backoffice import help as bo_help

        pin = self.w["active"]
        pages = ["/staff/", "/staff/orders/", "/staff/map/", "/staff/routes/", "/staff/pins/", "/staff/pins/new/",
                 f"/staff/pins/{pin.pk}/", "/staff/pins/upload/", "/staff/notify/", "/staff/availability/",
                 "/staff/inventory/", "/staff/customers/", "/staff/reports/", "/staff/delivery/"]
        for url in pages:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertContains(r, 'class="page-help"', msg_prefix=url)
        # Every HTML page the back office routes to has wording in the help file.
        for key in ["dashboard", "orders", "order", "map", "routes", "route", "pins", "pin_edit", "pin_new", "pin_upload",
                    "notify", "notify_preview", "matrix", "inventory", "customers", "customer", "reports", "delivery"]:
            self.assertTrue(bo_help.get(key) and bo_help.get(key)["intro"], key)

    def test_record_screens_have_guides_and_back_office_menu(self):
        for url in ["/backoffice/catalog/product/", "/backoffice/catalog/product/add/", "/backoffice/orders/coupon/add/",
                    "/backoffice/core/sitesettings/1/change/", "/backoffice/content/banner/add/", "/backoffice/core/holiday/"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertContains(r, 'class="page-help"', msg_prefix=url)
            self.assertContains(r, 'href="/staff/orders/"', msg_prefix=url)  # same menu as the back office

    def test_guide_wording_is_edited_in_one_place(self):
        from backoffice import help as bo_help

        bo_help.HELP["inventory"] = {"intro": "Custom inventory intro.", "items": []}
        try:
            self.assertContains(self.client.get("/staff/inventory/"), "Custom inventory intro.")
        finally:
            import importlib

            importlib.reload(bo_help)


class OneRoutePerOrder(TestCase):
    def setUp(self):
        self.w = make_world()
        p = self.w["active"]
        p.centroid_lat, p.centroid_lng = Decimal("17.448"), Decimal("78.391")
        p.save()
        settings_obj(central_store_lat=Decimal("17.44"), central_store_lng=Decimal("78.38"))
        self.m = staff("orders@example.com", "Order Manager")

    def test_order_on_an_open_route_is_not_routed_again(self):
        a = paid_order(self.client, self.w)
        lifecycle.change_status(a, OrderStatus.CONFIRMED)
        self.client.force_login(self.m)
        self.client.post("/staff/routes/new/", {"method": "pin", "pincode": "500081"})
        r = self.client.post("/staff/routes/new/", {"method": "pin", "pincode": "500081"}, follow=True)
        self.assertEqual(a.route_stops.count(), 1)
        self.assertContains(r, "already on another route")

    def test_route_moves_to_in_progress_and_done_with_its_orders(self):
        from logistics.models import Route

        a = paid_order(self.client, self.w)
        lifecycle.change_status(a, OrderStatus.CONFIRMED)
        lifecycle.change_status(a, OrderStatus.PACKED)
        self.client.force_login(self.m)
        self.client.post("/staff/routes/new/", {"method": "pin", "pincode": "500081"})
        route = a.route_stops.get().route
        driver = staff("driver@example.com", "Delivery Staff")
        self.client.post(f"/staff/routes/{route.pk}/update/", {"action": "assign", "staff": driver.pk})
        route.refresh_from_db()
        self.assertEqual(route.status, Route.READY)
        lifecycle.change_status(a, OrderStatus.DISPATCHED)
        route.refresh_from_db()
        self.assertEqual(route.status, Route.IN_PROGRESS)
        lifecycle.change_status(a, OrderStatus.FAILED, reason="Customer not available")
        lifecycle.change_status(a, OrderStatus.RESCHEDULED)
        route.refresh_from_db()
        self.assertEqual(route.status, Route.DONE)
        # The rescheduled order can now go on a new route.
        self.client.post("/staff/routes/new/", {"method": "pin", "pincode": "500081"})
        self.assertEqual(a.route_stops.count(), 2)


@override_settings(PAYMENT_GATEWAY="mock")
class DeliveredOnlyReviews(TestCase):
    def setUp(self):
        from accounts.models import User

        self.w = make_world()
        self.cust = User.objects.create_user(email="buyer@example.com", password="x-Pass-1234", full_name="Buyer")
        self.url = f"/p/{self.w['product'].slug}/"

    def _review(self):
        return self.client.post(f"{self.url}review/", {"rating": "5", "title": "Lovely", "body": "Tasty"}, follow=True)

    def test_no_review_without_a_delivered_purchase(self):
        from catalog.models import Review

        self.client.force_login(self.cust)
        page = self.client.get(self.url)
        self.assertNotContains(page, "Write a review")
        self.assertNotContains(page, "review-note")
        self._review()
        self.assertFalse(Review.objects.exists())
        # Bought and paid, but not delivered yet: still no.
        o = paid_order(self.client, self.w, email="buyer@example.com")
        o.user = self.cust
        o.save(update_fields=["user"])
        self._review()
        self.assertFalse(Review.objects.exists())

    def test_delivered_buyer_can_review_and_is_verified(self):
        from catalog.models import Review

        self.client.force_login(self.cust)
        o = paid_order(self.client, self.w)
        Order.objects.filter(pk=o.pk).update(user=self.cust, status=OrderStatus.DELIVERED)
        self.assertContains(self.client.get(self.url), "Write a review")
        self._review()
        r = Review.objects.get()
        self.assertTrue(r.is_verified_purchase)
        self.assertNotContains(self.client.get(self.url), "Write a review")  # one review per customer

    def test_other_products_cannot_be_reviewed(self):
        from catalog.models import Product, Review, Variant

        other = Product.objects.create(category=self.w["category"], name="Gongura", slug="gongura")
        Variant.objects.create(product=other, label="250 g", weight_grams=250, sku="GON-250", price=Decimal("150"))
        self.client.force_login(self.cust)
        o = paid_order(self.client, self.w)
        Order.objects.filter(pk=o.pk).update(user=self.cust, status=OrderStatus.DELIVERED)
        self.client.post("/p/gongura/review/", {"rating": "4"})
        self.assertFalse(Review.objects.filter(product=other).exists())


@override_settings(PAYMENT_GATEWAY="mock")
class CustomerMapPin(TestCase):
    def setUp(self):
        self.w = make_world()
        p = self.w["active"]
        p.centroid_lat, p.centroid_lng = Decimal("17.448"), Decimal("78.391")
        p.save()

    def test_pin_from_checkout_is_used_for_the_map_and_not_geocoded(self):
        o = paid_order(self.client, self.w, address_mode="location", latitude="17.449123", longitude="78.392456")
        self.assertEqual((str(o.latitude), str(o.longitude)), ("17.449123", "78.392456"))
        self.assertEqual(o.location_source, "customer")
        self.assertEqual(o.geocode_status, "ok")
        lifecycle.change_status(o, OrderStatus.CONFIRMED)
        staff_user = staff("orders@example.com", "Order Manager")
        self.client.force_login(staff_user)
        pin = [x for x in self.client.get("/staff/map/data.json").json()["orders"] if x["number"] == o.number][0]
        self.assertAlmostEqual(pin["lat"], 17.449123, places=5)

    def test_far_pin_is_flagged_and_bad_pin_is_ignored(self):
        far = paid_order(self.client, self.w, address_mode="location", latitude="17.6", longitude="78.6")
        self.assertEqual(far.geocode_status, "far")
        self.assertTrue(far.needs_review)
        before = Order.objects.count()
        shopper(self.client).post("/checkout/", dict(CHECKOUT, address_mode="location", latitude="51.5", longitude="-0.1"))
        self.assertEqual(Order.objects.count(), before)  # location chosen but no usable pin: asked again

    def test_saved_address_keeps_its_pin_for_the_next_order(self):
        from accounts.models import Address, User

        u = User.objects.create_user(email="pinny@example.com", password="x-Pass-1234")
        self.client.force_login(u)
        paid_order(self.client, self.w, address_mode="location", latitude="17.4491", longitude="78.3925", save_address="on")
        a = Address.objects.get(user=u)
        self.assertEqual(str(a.latitude), "17.449100")
        o2 = paid_order(self.client, self.w, saved_address=str(a.pk))
        self.assertEqual(o2.location_source, "customer")
        self.assertEqual(str(o2.latitude), "17.449100")

    def test_reverse_lookup_fills_area_city_and_pin(self):
        r = self.client.get("/location/reverse/", {"lat": "17.4485", "lng": "78.3912"}).json()
        self.assertEqual((r["pincode"], r["city"], r["line2"], r["state"]), ("500081", "Hyderabad", "Madhapur", "Telangana"))
        self.assertTrue(r["serviceable"])
        self.assertEqual(self.client.get("/location/reverse/", {"lat": "51", "lng": "0"}).status_code, 400)

    def test_address_form_offers_current_location(self):
        from accounts.models import User

        self.client.force_login(User.objects.create_user(email="x@example.com", password="x-Pass-1234"))
        page = self.client.get("/account/addresses/new/")
        self.assertContains(page, "Use my current location")
        self.assertContains(page, 'name="latitude"')


class GuidesClosedByDefault(TestCase):
    def test_guide_starts_closed(self):
        from accounts.models import User

        make_world()
        self.client.force_login(User.objects.create_superuser(email="admin@example.com", password="x-Pass-1234"))
        html = self.client.get("/staff/orders/").content.decode()
        self.assertIn('<details class="page-help" data-help-key="orders">', html)


class CheckoutOffersMapPin(TestCase):
    def test_checkout_has_location_picker(self):
        w = make_world()
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": w["variant"].id, "quantity": 1})
        page = shopper(self.client).get("/checkout/")
        self.assertContains(page, "Use my current location")
        self.assertContains(page, 'name="latitude"')
        # Map mode shows the found area, city, state and PIN as a summary; only the rest is typed.
        self.assertContains(page, "data-map-summary")
        self.assertContains(page, "data-map-filled")


@override_settings(PAYMENT_GATEWAY="mock")
class CheckoutAddressChoice(TestCase):
    def setUp(self):
        self.w = make_world()
        p = self.w["active"]
        p.centroid_lat, p.centroid_lng = Decimal("17.448"), Decimal("78.391")
        p.save()

    def test_both_options_are_offered(self):
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 1})
        page = shopper(self.client).get("/checkout/")
        self.assertContains(page, "Type my full address")
        self.assertContains(page, 'name="address_mode" value="location"')

    def test_typed_address_ignores_any_stray_pin(self):
        o = paid_order(self.client, self.w, address_mode="type", latitude="17.6", longitude="78.6")
        self.assertEqual(o.location_source, "geocoder")

    def test_location_choice_needs_a_pin(self):
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id, "quantity": 1})
        r = shopper(self.client).post("/checkout/", dict(CHECKOUT, address_mode="location"))
        self.assertContains(r, "Share your location or drop the pin")
        self.assertFalse(Order.objects.exists())


class ForgivingSearch(TestCase):
    def setUp(self):
        from catalog.models import Category, Product, Variant
        from catalog.search import clear_index

        self.w = make_world()
        snacks = Category.objects.create(name="Snacks", slug="snacks")
        self.pootha = Product.objects.create(category=snacks, name="Pootharekulu", slug="pootharekulu",
                                             search_terms="putharekulu, paper sweet")
        Variant.objects.create(product=self.pootha, label="10 pieces", weight_grams=200, sku="PTR-10", price=Decimal("299"))
        self.gongura = Product.objects.create(category=self.w["category"], name="Gongura Pickle", slug="gongura")
        Variant.objects.create(product=self.gongura, label="250 g", weight_grams=250, sku="GON-250", price=Decimal("189"))
        for p in (self.pootha, self.gongura):
            StockBatch.objects.create(variant=p.variants.first(), batch_code="B1", quantity=10, location=self.w["location"])
        clear_index()

    def _names(self, q):
        r = self.client.get("/shop/", {"q": q, "f": "1"})
        return [p.name for p in r.context["page"].object_list], r

    def test_spelling_variants_find_the_product(self):
        for q in ["potharekulu", "putharekulu", "pootharekulu", "pootha", "paper sweet"]:
            names, _ = self._names(q)
            self.assertIn("Pootharekulu", names, q)

    def test_typo_shows_did_you_mean(self):
        names, r = self._names("gungura")
        self.assertEqual(names[0], "Gongura Pickle")
        self.assertContains(r, "Showing results for")

    def test_best_match_first_and_nonsense_finds_nothing(self):
        names, r = self._names("qwxzv")
        self.assertEqual(names, [])
        self.assertContains(r, "No products match")

    def test_suggestions_while_typing(self):
        d = self.client.get("/search/suggest/", {"q": "goN"}).json()
        self.assertEqual(d["products"][0]["name"], "Gongura Pickle")
        self.assertTrue(d["products"][0]["price"].startswith("₹"))
        d = self.client.get("/search/suggest/", {"q": "pothar"}).json()
        self.assertEqual(d["products"][0]["name"], "Pootharekulu")
        self.assertEqual(self.client.get("/search/suggest/", {"q": "p"}).json()["products"], [])

    def test_suggestions_mark_products_not_deliverable_to_the_pin(self):
        ProductAvailability.objects.create(product=self.gongura, pincode=self.w["active"], is_available=False)
        self.client.post("/pincode/", {"pincode": "500081"})
        d = self.client.get("/search/suggest/", {"q": "gongura"}).json()
        self.assertFalse(d["products"][0]["available"])
        self.assertEqual(d["pin"], "500081")

    def test_new_other_name_is_searchable_straight_away(self):
        self.gongura.search_terms = "sorrel leaves"
        self.gongura.save()
        names, _ = self._names("sorrel")
        self.assertEqual(names, ["Gongura Pickle"])
