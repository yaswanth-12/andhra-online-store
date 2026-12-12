"""Part B acceptance criteria: B4.8 priority, C4 8, 9, 13, 14, 15, 16 and B5."""
import datetime
import io
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from core.models import AuditLog, Holiday, SiteSettings
from core.roles import sync_roles
from locations.models import NotifySignup, PinCode
from logistics import priority, routing
from logistics.models import Route
from orders import lifecycle, payments
from orders.models import Order, OrderStatus, PaymentStatus

from .factories import CHECKOUT, make_world, shopper

TZ = timezone.get_current_timezone()


def paid_order(client, w, qty=1, **over):
    client.post("/pincode/", {"pincode": over.get("pincode", "500081")})
    client.post("/cart/add/", {"variant": w["variant"].id, "quantity": qty})
    shopper(client).post("/checkout/", dict(CHECKOUT, **over))
    order = Order.objects.latest("id")
    attempt = order.payments.latest("id")
    body = payments.build_mock_event(attempt, "success")
    payments.process_event(gateway_name="mock", body=body, signature=payments.sign(body, settings.MOCK_WEBHOOK_SECRET),
                           event_id=f"e-{order.number}", secret=settings.MOCK_WEBHOOK_SECRET)
    order.refresh_from_db()
    return order


def staff(email, role):
    sync_roles()
    u = User.objects.create_user(email=email, password="x-Pass-1234", is_staff=True, full_name=email.split("@")[0])
    u.groups.add(Group.objects.get(name=role))
    return u


@override_settings(PAYMENT_GATEWAY="mock")
class LifecycleTests(TestCase):
    def setUp(self):
        self.w = make_world()
        for p in (self.w["active"], self.w["active2"]):
            p.centroid_lat, p.centroid_lng = Decimal("17.448"), Decimal("78.391")
            p.save()
        s = SiteSettings.get()
        s.central_store_lat, s.central_store_lng = Decimal("17.44"), Decimal("78.38")
        s.save()

    def stock(self):
        return self.w["variant"].sellable_stock()

    def test_confirm_reduces_stock_once_cancel_restores_and_refunds(self):
        o = paid_order(self.client, self.w, qty=2)
        self.assertEqual(o.status, OrderStatus.PAID)
        self.assertEqual(self.stock(), 10)  # payment does not touch stock
        lifecycle.change_status(o, OrderStatus.CONFIRMED)
        self.assertEqual(self.stock(), 8)
        o.refresh_from_db()
        self.assertIsNotNone(o.due_date)
        self.assertTrue(o.priority)
        with self.assertRaises(lifecycle.TransitionError):
            lifecycle.change_status(o, OrderStatus.CONFIRMED)
        self.assertEqual(self.stock(), 8)
        lifecycle.change_status(o, OrderStatus.CANCELLED, reason="Customer asked")
        o.refresh_from_db()
        self.assertEqual(self.stock(), 10)
        self.assertEqual(o.payment_status, PaymentStatus.REFUNDED)
        self.assertEqual(o.refunds.get().status, "processed")
        self.assertTrue(any("Refund" in m.subject for m in mail.outbox))

    def test_failed_delivery_needs_reason_and_reschedule(self):
        o = paid_order(self.client, self.w)
        driver = staff("d@example.com", "Delivery Staff")
        for st in (OrderStatus.CONFIRMED, OrderStatus.PACKED):
            o = lifecycle.change_status(o, st)
        o = lifecycle.change_status(o, OrderStatus.ASSIGNED, staff=driver)
        o = lifecycle.change_status(o, OrderStatus.DISPATCHED)
        with self.assertRaises(lifecycle.TransitionError):
            lifecycle.change_status(o, OrderStatus.FAILED)
        o = lifecycle.change_status(o, OrderStatus.FAILED, reason="Door locked")
        o = lifecycle.change_status(o, OrderStatus.RESCHEDULED)
        self.assertEqual(o.status, OrderStatus.RESCHEDULED)

    def test_inactive_pin_flags_open_orders_and_blocks_new(self):
        o = paid_order(self.client, self.w)
        pin = self.w["active"]
        pin.status = PinCode.INACTIVE
        pin.save()
        o.refresh_from_db()
        self.assertTrue(o.needs_review)
        self.client.post("/cart/add/", {"variant": self.w["variant"].id})
        r = shopper(self.client).get("/checkout/")
        self.assertRedirects(r, "/cart/")

    def test_active_pin_notifies_subscribers_with_unsubscribe(self):
        NotifySignup.objects.create(pincode="500072", email="a@example.com", consent=True)
        NotifySignup.objects.create(pincode="500072", email="b@example.com", consent=True, unsubscribed_at=timezone.now())
        s = SiteSettings.get()
        s.notify_auto_send = True
        s.save()
        mail.outbox.clear()
        soon = self.w["soon"]
        soon.status = PinCode.ACTIVE
        soon.save()
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        signup = NotifySignup.objects.get(email="a@example.com")
        self.assertIn(signup.unsubscribe_token, m.body)
        self.assertIn("List-Unsubscribe", m.extra_headers)
        self.assertIsNotNone(signup.notified_at)
        self.assertEqual(self.client.post(f"/unsubscribe/{signup.unsubscribe_token}/").status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="notify.send").exists())

    def test_manual_send_from_preview(self):
        NotifySignup.objects.create(pincode="500072", email="a@example.com", consent=True)
        admin = User.objects.create_superuser(email="admin@example.com", password="x-Pass-1234")
        self.client.force_login(admin)
        soon = self.w["soon"]
        r = self.client.post(f"/staff/pins/{soon.pk}/", {
            "code": soon.code, "city": soon.city, "area_name": soon.area_name, "group": soon.group_id, "status": "active",
            "delivery_charge": "40", "delivery_method": "own_staff",
            "slots-TOTAL_FORMS": "0", "slots-INITIAL_FORMS": "0", "slots-MIN_NUM_FORMS": "0", "slots-MAX_NUM_FORMS": "1000"})
        self.assertRedirects(r, "/staff/notify/500072/")
        mail.outbox.clear()
        self.client.post("/staff/notify/500072/")
        self.assertEqual(len(mail.outbox), 1)


@override_settings(PAYMENT_GATEWAY="mock")
class PriorityTests(TestCase):
    """B4.8 acceptance criteria."""

    def setUp(self):
        self.w = make_world()
        s = SiteSettings.get()
        s.delivery_promise_days = 2
        s.save()
        self.order = paid_order(self.client, self.w)
        self.w["product"].is_perishable = False
        self.w["product"].save()
        self.order.items.update(is_perishable=False)

    def confirm_at(self, dt):
        lifecycle.change_status(self.order, OrderStatus.CONFIRMED)
        self.order.refresh_from_db()
        self.order.confirmed_at = dt
        self.order.due_date = priority.compute_due_date(self.order)
        self.order.save()

    def test_normal_on_day_one_then_high(self):
        mon = datetime.datetime(2027, 3, 1, 10, 0, tzinfo=TZ)
        self.confirm_at(mon)
        self.assertEqual(self.order.due_date, datetime.date(2027, 3, 3))
        self.assertEqual(priority.compute_priority(self.order, datetime.date(2027, 3, 1)), "normal")
        self.assertEqual(priority.compute_priority(self.order, datetime.date(2027, 3, 2)), "high")
        self.assertEqual(priority.compute_priority(self.order, datetime.date(2027, 3, 3)), "urgent")

    def test_overdue_undispatched_is_urgent(self):
        self.confirm_at(datetime.datetime(2027, 3, 1, 10, 0, tzinfo=TZ))
        self.assertEqual(priority.compute_priority(self.order, datetime.date(2027, 3, 5)), "urgent")

    def test_sunday_and_holiday_start_next_working_day(self):
        Holiday.objects.create(date=datetime.date(2027, 3, 8), name="Test")
        self.confirm_at(datetime.datetime(2027, 3, 7, 10, 0, tzinfo=TZ))  # Sunday
        self.assertEqual(self.order.due_date, datetime.date(2027, 3, 11))  # start Tue 9th + 2 working days

    def test_perishable_raises_priority(self):
        self.order.items.update(is_perishable=True)
        self.confirm_at(datetime.datetime(2027, 3, 1, 10, 0, tzinfo=TZ))
        self.assertEqual(priority.compute_priority(self.order, datetime.date(2027, 3, 1)), "high")
        self.assertEqual(priority.compute_priority(self.order, datetime.date(2027, 3, 2)), "urgent")

    def test_priority_changes_are_audited(self):
        self.confirm_at(datetime.datetime(2027, 3, 1, 10, 0, tzinfo=TZ))
        priority.refresh_priority(self.order, today=datetime.date(2027, 3, 2))
        self.assertTrue(AuditLog.objects.filter(action="order.priority", object_id=str(self.order.pk)).exists())


@override_settings(PAYMENT_GATEWAY="mock")
class MapRouteTests(TestCase):
    def setUp(self):
        self.w = make_world()
        for p, lat, lng in ((self.w["active"], "17.448", "78.391"), (self.w["active2"], "16.4996", "80.656")):
            p.centroid_lat, p.centroid_lng = Decimal(lat), Decimal(lng)
            p.save()
        s = SiteSettings.get()
        s.central_store_lat, s.central_store_lng = Decimal("17.44"), Decimal("78.38")
        s.nav_max_stops_per_link = 2
        s.save()
        self.orders = [paid_order(self.client, self.w) for _ in range(4)]
        for o in self.orders:
            lifecycle.change_status(o, OrderStatus.CONFIRMED)
        self.admin = User.objects.create_superuser(email="admin@example.com", password="x-Pass-1234")

    def test_map_shows_only_serviceable_orders_with_details(self):
        c = self.client
        c.force_login(self.admin)
        d = c.get("/staff/map/data.json").json()
        self.assertEqual(len(d["orders"]), 4)
        o = d["orders"][0]
        for key in ("number", "placed", "priority", "status", "items", "weight_kg", "customer", "phone", "address", "pincode", "slot", "notes", "payment"):
            self.assertIn(key, o)
        PinCode.objects.filter(pk=self.w["active"].pk).update(status=PinCode.INACTIVE)
        self.assertEqual(len(c.get("/staff/map/data.json").json()["orders"]), 0)

    def test_route_sheet_follows_screen_order_with_pin_and_area(self):
        self.client.force_login(self.admin)
        r = self.client.post("/staff/routes/new/", {"method": "selection", "orders": [o.id for o in self.orders], "name": "Test"})
        route = Route.objects.get()
        self.assertRedirects(r, f"/staff/routes/{route.pk}/")
        ids = list(route.stops.order_by("sequence").values_list("order_id", flat=True))
        new = list(reversed(ids))
        routing.reorder(route, new)
        self.assertEqual(list(route.stops.order_by("sequence").values_list("order_id", flat=True)), new)
        self.assertIn("500081 Madhapur", route.pin_summary())
        r = self.client.get(f"/staff/routes/{route.pk}/sheet.pdf")
        self.assertEqual(r["Content-Type"], "application/pdf")
        from logistics.pdf import route_sheet_pdf
        from backoffice.views_map import _stop_rows

        rows = _stop_rows(route, False)
        self.assertEqual([r["order"].id for r in rows], new)
        links = routing.navigation_links(route)
        self.assertEqual(len(links), 2)  # 4 stops, 2 per link -> 2 legs (+store)
        self.assertTrue(all("google.com/maps/dir" in l["url"] for l in links))

    def test_area_polygon(self):
        poly = [[17.0, 78.0], [17.0, 79.0], [18.0, 79.0], [18.0, 78.0]]
        self.assertEqual(len(routing.orders_in_polygon(poly)), 4)
        self.assertEqual(len(routing.orders_in_polygon([[10, 10], [10, 11], [11, 11]])), 0)


@override_settings(PAYMENT_GATEWAY="mock")
class RoleTests(TestCase):
    """C4 16: delivery staff see only their assigned orders, no pricing, no reports."""

    def setUp(self):
        self.w = make_world()
        self.ravi = staff("ravi@example.com", "Delivery Staff")
        self.other = staff("other@example.com", "Delivery Staff")
        self.mine = paid_order(self.client, self.w)
        self.theirs = paid_order(self.client, self.w)
        for o, who in ((self.mine, self.ravi), (self.theirs, self.other)):
            for st in (OrderStatus.CONFIRMED, OrderStatus.PACKED):
                o = lifecycle.change_status(o, st)
            lifecycle.change_status(o, OrderStatus.ASSIGNED, staff=who)
        self.client.force_login(self.ravi)

    def test_only_assigned_orders_and_no_prices(self):
        r = self.client.get("/staff/delivery/")
        self.assertContains(r, self.mine.number)
        self.assertNotContains(r, self.theirs.number)
        self.assertNotContains(r, "₹")
        for url in ("/staff/orders/", f"/staff/orders/{self.theirs.number}/", "/staff/reports/", "/staff/map/data.json", "/staff/inventory/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_staff_updates_status_and_cannot_touch_others(self):
        r = self.client.post(f"/staff/delivery/{self.mine.number}/", {"status": "failed", "reason": ""})
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.status, OrderStatus.ASSIGNED)  # reason required
        self.client.post(f"/staff/delivery/{self.mine.number}/", {"status": "delivered"})
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.status, OrderStatus.DELIVERED)
        self.assertEqual(self.client.post(f"/staff/delivery/{self.theirs.number}/", {"status": "delivered"}).status_code, 403)

    def test_admin_actions_audited(self):
        admin = User.objects.create_superuser(email="admin@example.com", password="x-Pass-1234")
        self.client.force_login(admin)
        self.client.get(f"/staff/customers/")
        self.assertTrue(AuditLog.objects.filter(action="customer.list", user=admin).exists())


class PinToolsTests(TestCase):
    def setUp(self):
        self.w = make_world()
        self.admin = User.objects.create_superuser(email="admin@example.com", password="x-Pass-1234")
        self.client.force_login(self.admin)

    def test_csv_upload_and_copy(self):
        f = io.BytesIO(b"code,city,area_name,status,delivery_charge\n500016,Hyderabad,Begumpet,active,45\n500081,Hyderabad,Madhapur,active,35\n12,x,y,active,1\n")
        f.name = "pins.csv"
        r = self.client.post("/staff/pins/upload/", {"file": f})
        self.assertContains(r, "Created 1, updated 1")
        self.assertContains(r, "Line 4")
        self.assertEqual(PinCode.objects.get(code="500081").delivery_charge, Decimal("35"))
        src = PinCode.objects.get(code="500081")
        dst = PinCode.objects.get(code="500016")
        self.client.post("/staff/pins/copy/", {"source": src.pk, "targets": [dst.pk], "include_slots": "on"})
        dst.refresh_from_db()
        self.assertEqual(dst.free_delivery_threshold, src.free_delivery_threshold)

    def test_matrix_toggle(self):
        r = self.client.post("/staff/availability/set/", {"by": "pin", "product": self.w["product"].pk, "col": self.w["active"].pk, "state": "off"})
        self.assertFalse(r.json()["effective"])
        from catalog.services import offers_for_variants, pin_info
        self.assertFalse(offers_for_variants([self.w["variant"]], pin_info("500081"))[self.w["variant"].id].available)
