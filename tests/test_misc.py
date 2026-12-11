import datetime
from decimal import Decimal

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from accounts.models import OTPCode, User
from core import workdays
from core.models import Holiday, SiteSettings
from locations.models import NotifySignup, PinHistory
from orders.models import CartItem, Coupon
from orders.pricing import compute
from catalog.services import pin_info

from .factories import make_world


class NotifyTests(TestCase):
    def setUp(self):
        make_world()

    def test_signup_dedupe_and_unsubscribe(self):
        data = {"pincode": "500072", "email": "a@example.com", "consent": "on"}
        self.client.post("/notify/", data)
        self.client.post("/notify/", dict(data, email="A@example.com"))
        self.assertEqual(NotifySignup.objects.count(), 1)
        s = NotifySignup.objects.get()
        self.assertTrue(s.consent and s.consent_text)
        self.client.post(f"/unsubscribe/{s.unsubscribe_token}/")
        s.refresh_from_db()
        self.assertIsNotNone(s.unsubscribed_at)
        self.assertFalse(s.is_subscribed)

    def test_consent_required(self):
        self.client.post("/notify/", {"pincode": "500072", "email": "b@example.com"})
        self.assertFalse(NotifySignup.objects.exists())

    def test_coming_soon_page_shows_notify_form(self):
        self.client.post("/pincode/", {"pincode": "500072"})
        self.assertContains(self.client.get("/shop/"), "Notify me when delivery starts")
        self.assertEqual(PinHistory.objects.get().status_at_time, "coming_soon")


class OTPTests(TestCase):
    def setUp(self):
        make_world()

    def test_email_otp_creates_account_and_merges_cart_and_pin(self):
        from catalog.models import Variant
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": Variant.objects.get().id})
        self.client.post("/account/login/", {"mode": "otp", "otp-identifier": "new@example.com"})
        code = mail.outbox[-1].body.split()[0]
        r = self.client.post("/account/login/verify/", {"code": code})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(email="new@example.com")
        self.assertEqual(u.preferred_pincode, "500081")
        self.assertEqual(CartItem.objects.get().cart.user, u)

    def test_wrong_code_and_attempt_limit(self):
        self.client.post("/account/login/", {"mode": "otp", "otp-identifier": "x@example.com"})
        for _ in range(OTPCode.MAX_ATTEMPTS):
            self.client.post("/account/login/verify/", {"code": "000000"})
        code = mail.outbox[-1].body.split()[0]
        self.client.post("/account/login/verify/", {"code": code})
        self.assertFalse(User.objects.filter(email="x@example.com").exists())

    def test_password_login_by_phone(self):
        User.objects.create_user(phone="9876543210", password="S3cure-pass-99")
        r = self.client.post("/account/login/", {"mode": "password", "pw-identifier": "+91 98765 43210", "pw-password": "S3cure-pass-99"})
        self.assertEqual(r.status_code, 302)


class CouponTests(TestCase):
    def setUp(self):
        self.w = make_world()

    def test_percent_and_bxgy(self):
        v = self.w["variant"]
        pct = Coupon.objects.create(code="TEN", kind="percent", value=Decimal("10"))
        t = compute([(v, 2, None)], pin_info("500081"), coupon=pct)
        self.assertEqual(t.discount_total, Decimal("60.00"))
        b = Coupon.objects.create(code="B2G1", kind="bxgy", buy_quantity=2, get_quantity=1)
        t = compute([(v, 3, None)], pin_info("500081"), coupon=b)
        self.assertEqual(t.discount_total, Decimal("300.00"))

    def test_min_order(self):
        c = Coupon.objects.create(code="BIG", kind="flat", value=Decimal("50"), min_order_value=Decimal("1000"))
        t = compute([(self.w["variant"], 1, None)], pin_info("500081"), coupon=c)
        self.assertTrue(t.coupon_error)
        self.assertEqual(t.discount_total, 0)


class WorkdayTests(TestCase):
    """B4.8 delivery clock rules used for estimated delivery."""

    def test_clock_rules(self):
        s = SiteSettings.get()
        tz = timezone.get_current_timezone()
        mon = datetime.datetime(2027, 3, 1, 10, 0, tzinfo=tz)  # Monday before cut-off
        self.assertEqual(workdays.clock_start_day(mon), datetime.date(2027, 3, 1))
        late = mon.replace(hour=18)
        self.assertEqual(workdays.clock_start_day(late), datetime.date(2027, 3, 2))
        sun = datetime.datetime(2027, 3, 7, 10, 0, tzinfo=tz)
        self.assertEqual(workdays.clock_start_day(sun), datetime.date(2027, 3, 8))
        Holiday.objects.create(date=datetime.date(2027, 3, 8), name="Test holiday")
        self.assertEqual(workdays.clock_start_day(sun), datetime.date(2027, 3, 9))
        sat = datetime.datetime(2027, 3, 6, 10, 0, tzinfo=tz)
        self.assertEqual(workdays.due_date(sat, 2), datetime.date(2027, 3, 10))
