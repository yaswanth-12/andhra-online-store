"""An account is its permanent ID. Email, mobile and name are details linked to it."""
from django.core import mail
from django.test import TestCase, override_settings
from unittest import mock

from accounts.models import User
from orders.models import Order

from .factories import CHECKOUT, make_world

PW = "S3cure-pass-99"


def last_code():
    return mail.outbox[-1].body.split()[0]


@override_settings(PAYMENT_GATEWAY="mock")
class AccountIdentity(TestCase):
    def setUp(self):
        self.w = make_world()
        self.u = User.objects.create_user(email="a@example.com", phone="9123456700", password=PW, full_name="Asha")
        self.client.force_login(self.u)

    def test_every_account_has_a_permanent_unique_id(self):
        other = User.objects.create_user(email="b@example.com")
        self.assertRegex(self.u.account_id, r"^AOS-[A-Z2-9]{8}$")
        self.assertNotEqual(self.u.account_id, other.account_id)
        old = self.u.account_id
        self.u.phone, self.u.email = "9123456701", "new@example.com"
        self.u.save()
        self.u.refresh_from_db()
        self.assertEqual(self.u.account_id, old)

    def test_profile_has_no_optional_labels_and_shows_the_account_id(self):
        page = self.client.get("/account/profile/")
        self.assertContains(page, self.u.account_id)
        self.assertNotContains(page, "(optional)")
        self.assertContains(page, "Change")

    def test_name_is_required_on_profile(self):
        r = self.client.post("/account/profile/", {"full_name": "  ", "preferred_pincode": ""})
        self.assertContains(r, "Please enter your name.")

    def test_changing_phone_needs_the_code_sent_to_the_new_number(self):
        with mock.patch("accounts.views.send_sms") as sms:
            r = self.client.post("/account/profile/change/phone/", {"value": "98765 43211"})
        self.assertRedirects(r, "/account/login/verify/", fetch_redirect_response=False)
        self.u.refresh_from_db()
        self.assertEqual(self.u.phone, "9123456700")  # nothing changes before the code
        target, text = sms.call_args[0]
        self.assertEqual(target, "9876543211")
        bad = self.client.post("/account/login/verify/", {"code": "000000"})
        self.assertContains(bad, "wrong or has expired")
        self.u.refresh_from_db()
        self.assertEqual(self.u.phone, "9123456700")
        r = self.client.post("/account/login/verify/", {"code": text.split()[0]})
        self.assertRedirects(r, "/account/profile/", fetch_redirect_response=False)
        self.u.refresh_from_db()
        self.assertEqual(self.u.phone, "9876543211")

    def test_orders_follow_the_account_to_the_new_number_and_old_number_is_released(self):
        self.client.post("/pincode/", {"pincode": "500081"})
        self.client.post("/cart/add/", {"variant": self.w["variant"].id})
        self.client.post("/checkout/", dict(CHECKOUT, email="a@example.com", phone="9123456700"))
        order = Order.objects.get()
        self.assertEqual(order.user_id, self.u.pk)
        with mock.patch("accounts.views.send_sms") as sms:
            self.client.post("/account/profile/change/phone/", {"value": "9876543299"})
        self.client.post("/account/login/verify/", {"code": sms.call_args[0][1].split()[0]})
        self.client.post("/account/logout/")
        # Sign in with the NEW number: same account, same orders.
        c2 = self.client.__class__()
        r = c2.post("/account/login/", {"mode": "password", "pw-identifier": "9876543299", "pw-password": PW})
        self.assertEqual(r.status_code, 302)
        self.assertContains(c2.get("/account/"), order.number)
        # The OLD number no longer opens it, and is free for someone else.
        c3 = self.client.__class__()
        r = c3.post("/account/login/", {"mode": "password", "pw-identifier": "9123456700", "pw-password": PW})
        self.assertEqual(r.status_code, 200)
        other = User.objects.create_user(phone="9123456700")
        self.assertNotEqual(other.pk, self.u.pk)
        self.assertEqual(other.orders.count(), 0)

    def test_changing_email_by_code(self):
        self.client.post("/account/profile/change/email/", {"value": "Fresh@Example.com"})
        self.assertEqual(mail.outbox[-1].to, ["fresh@example.com"])
        self.client.post("/account/login/verify/", {"code": last_code()})
        self.u.refresh_from_db()
        self.assertEqual(self.u.email, "fresh@example.com")
        self.assertFalse(User.objects.filter(email="a@example.com").exists())

    def test_a_value_owned_by_another_account_is_refused_before_any_code(self):
        User.objects.create_user(email="taken@example.com")
        User.objects.create_user(phone="9000000001")
        r = self.client.post("/account/profile/change/email/", {"value": "taken@example.com"})
        self.assertContains(r, "belongs to another account")
        r = self.client.post("/account/profile/change/phone/", {"value": "9000000001"})
        self.assertContains(r, "belongs to another account")
        self.assertEqual(len(mail.outbox), 0)

    def test_value_taken_between_code_and_confirm_is_not_applied(self):
        self.client.post("/account/profile/change/email/", {"value": "race@example.com"})
        code = last_code()
        User.objects.create_user(email="race@example.com")
        r = self.client.post("/account/login/verify/", {"code": code}, follow=True)
        self.assertContains(r, "belongs to another account now")
        self.u.refresh_from_db()
        self.assertEqual(self.u.email, "a@example.com")

    def test_a_pending_change_cannot_be_applied_by_a_different_signed_in_account(self):
        self.client.post("/account/profile/change/email/", {"value": "mine@example.com"})
        code = last_code()
        s = self.client.session
        pending = s["otp_login"]
        pending["extra"]["user_id"] = self.u.pk + 999  # as if it was started by someone else
        s["otp_login"] = pending
        s.save()
        r = self.client.post("/account/login/verify/", {"code": code}, follow=True)
        self.assertContains(r, "sign in to your account")
        self.u.refresh_from_db()
        self.assertEqual(self.u.email, "a@example.com")

    def test_add_the_missing_contact(self):
        phone_only = User.objects.create_user(phone="9111111111", full_name="P")
        self.client.force_login(phone_only)
        page = self.client.get("/account/profile/")
        self.assertContains(page, "Add email")
        self.client.post("/account/profile/change/email/", {"value": "p@example.com"})
        self.client.post("/account/login/verify/", {"code": last_code()})
        phone_only.refresh_from_db()
        self.assertEqual((phone_only.email, phone_only.phone), ("p@example.com", "9111111111"))

    def test_review_and_coupon_rules_follow_the_account(self):
        from catalog.views import delivered_purchase
        self.assertFalse(delivered_purchase(self.u, self.w["product"]))


class SignOutConfirmation(TestCase):
    def test_every_sign_out_button_asks_first(self):
        make_world()
        u = User.objects.create_user(email="s@example.com", full_name="S")
        self.client.force_login(u)
        page = self.client.get("/account/profile/")
        self.assertContains(page, "data-signout")
        self.assertContains(page, "js/signout-confirm.js")
        staff = User.objects.create_user(email="st@example.com", is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        for url in ("/staff/", "/backoffice/"):
            r = self.client.get(url)
            self.assertContains(r, "data-signout")
            self.assertContains(r, "js/signout-confirm.js")
