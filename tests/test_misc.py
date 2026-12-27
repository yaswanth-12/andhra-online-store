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

    SIGNUP = {"full_name": "Lakshmi", "method": "email", "email": "new@example.com", "phone": "",
              "password": "S3cure-pass-99"}

    def test_email_signup_creates_account_and_merges_cart_and_pin(self):
        from catalog.models import Variant
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": Variant.objects.get().id})
        self.client.post("/account/register/", self.SIGNUP)
        self.assertEqual(mail.outbox[-1].to, ["new@example.com"])
        code = mail.outbox[-1].body.split()[0]
        r = self.client.post("/account/login/verify/", {"code": code})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(email="new@example.com")
        self.assertEqual(u.full_name, "Lakshmi")
        self.assertIsNone(u.phone)
        self.assertTrue(u.check_password("S3cure-pass-99"))
        self.assertEqual(u.preferred_pincode, "500081")
        self.assertEqual(CartItem.objects.get().cart.user, u)

    def test_phone_signup_sends_the_code_by_sms_not_email(self):
        from unittest import mock
        with mock.patch("accounts.views.send_sms") as sms:
            self.client.post("/account/register/", dict(self.SIGNUP, method="phone", email="", phone="98765 43210"))
        self.assertEqual(len(mail.outbox), 0)
        target, text = sms.call_args[0]
        self.assertEqual(target, "9876543210")
        self.client.post("/account/login/verify/", {"code": text.split()[0]})
        u = User.objects.get(phone="9876543210")
        self.assertEqual((u.full_name, u.email), ("Lakshmi", None))
        self.assertTrue(u.check_password("S3cure-pass-99"))

    def test_signup_needs_name_password_and_the_chosen_identifier(self):
        for bad in ({"full_name": ""}, {"password": ""}, {"email": ""}, {"method": "phone", "phone": ""}):
            r = self.client.post("/account/register/", dict(self.SIGNUP, **bad))
            self.assertEqual(r.status_code, 200, bad)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(User.objects.exists())

    def test_signup_rejects_an_identifier_already_in_use(self):
        User.objects.create_user(email="new@example.com")
        r = self.client.post("/account/register/", self.SIGNUP)
        self.assertContains(r, "already exists")
        self.assertEqual(len(mail.outbox), 0)

    def test_code_sign_in_does_not_create_accounts(self):
        r = self.client.post("/account/login/", {"mode": "otp", "otp-identifier": "nobody@example.com"})
        self.assertContains(r, "could not find an account")
        self.assertEqual(len(mail.outbox), 0)

    def test_wrong_code_and_attempt_limit(self):
        self.client.post("/account/register/", dict(self.SIGNUP, email="x@example.com"))
        for _ in range(OTPCode.MAX_ATTEMPTS):
            self.client.post("/account/login/verify/", {"code": "000000"})
        code = mail.outbox[-1].body.split()[0]
        self.client.post("/account/login/verify/", {"code": code})
        self.assertFalse(User.objects.filter(email="x@example.com").exists())

    def test_guest_checkout_goes_to_sign_in_and_comes_back_with_the_cart(self):
        from catalog.models import Variant
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": Variant.objects.get().id, "quantity": 2})
        r = self.client.get("/checkout/")
        self.assertRedirects(r, "/account/login/?next=/checkout/", fetch_redirect_response=False)
        self.assertContains(self.client.get(r.url), "Your cart is saved")
        self.client.post("/account/register/?next=/checkout/", dict(self.SIGNUP, next="/checkout/"))
        code = mail.outbox[-1].body.split()[0]
        r = self.client.post("/account/login/verify/", {"code": code})
        self.assertRedirects(r, "/checkout/", fetch_redirect_response=False)
        item = CartItem.objects.get()
        self.assertEqual((item.cart.user.email, item.quantity), ("new@example.com", 2))
        self.assertEqual(self.client.get("/checkout/").status_code, 200)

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


class StaffPagesForCustomers(TestCase):
    def test_customer_gets_a_friendly_staff_only_page_and_can_switch(self):
        self.client.force_login(User.objects.create_user(email="c@example.com", full_name="Cust"))
        with self.assertLogs("django.request", "WARNING") as logs:
            r = self.client.get("/staff/orders/")
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "You don't have access to this page", status_code=403)
        self.assertTrue(all("Traceback" not in m for m in logs.output))
        r = self.client.post("/account/logout/", {"next": "/account/login/?mode=password&next=/staff/orders/"})
        self.assertRedirects(r, "/account/login/?mode=password&next=/staff/orders/", fetch_redirect_response=False)

    def test_signed_out_visitor_goes_to_sign_in(self):
        r = self.client.get("/staff/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/account/login/", r.url)
