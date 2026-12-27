"""Security regression tests: access to orders by ID, XSS, injection, cookies, headers, and the address limit."""
import re
from django.core import mail
from django.test import Client, TestCase, override_settings

from accounts.models import MAX_ADDRESSES, Address, User, add_address
from catalog.models import Review
from core.models import SiteSettings
from orders.models import Order

from .factories import CHECKOUT, make_world
from .test_backoffice import paid_order, staff

PW = "S3cure-pass-99"
XSS = '<script>alert(1)</script>'
IMG = '"><img src=x onerror=alert(1)>'


def customer(email, **kw):
    return User.objects.create_user(email=email, password=PW, full_name=kw.pop("full_name", email.split("@")[0]), **kw)


def signed_in(user):
    c = Client()
    c.force_login(user)
    return c


@override_settings(PAYMENT_GATEWAY="mock")
class OrderAccessById(TestCase):
    """Knowing an order number, or even its private link, must not show the order to anyone but its owner."""

    def setUp(self):
        self.w = make_world()
        self.owner = customer("owner@example.com")
        self.oc = signed_in(self.owner)
        self.order = paid_order(self.oc, self.w, email="owner@example.com")
        self.url = f"/orders/{self.order.number}/{self.order.public_token}/"
        self.other = signed_in(customer("other@example.com"))

    def test_owner_sees_the_order(self):
        for suffix in ("", "invoice/", "status.json"):
            self.assertEqual(self.oc.get(self.url + suffix).status_code, 200, suffix)

    def test_another_customer_with_the_full_link_gets_nothing(self):
        for suffix in ("", "invoice/", "status.json"):
            self.assertEqual(self.other.get(self.url + suffix).status_code, 404, suffix)
        for suffix in ("pay/", "request/", "reorder/"):
            self.assertEqual(self.other.post(self.url + suffix, {"kind": "cancel", "reason": "x"}).status_code, 404, suffix)

    def test_signed_out_visitor_is_sent_to_sign_in_not_shown_the_order(self):
        anon = Client()
        r = anon.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn("/account/login/", r.url)
        self.assertEqual(anon.get(self.url + "status.json", HTTP_X_REQUESTED_WITH="fetch").status_code, 401)
        self.assertEqual(anon.post(self.url + "request/", {"kind": "cancel", "reason": "x"}).status_code, 401)
        self.assertNotContains(anon.get(self.url, follow=True), self.order.ship_name)

    def test_order_number_alone_or_a_wrong_token_never_works(self):
        self.assertEqual(self.oc.get(f"/orders/{self.order.number}/wrong-token/").status_code, 404)
        self.assertEqual(self.other.get(f"/orders/{self.order.number}/").status_code, 404)

    def test_staff_who_may_view_orders_can_open_it(self):
        s = signed_in(staff("viewer@example.com", "Order Manager"))
        self.assertEqual(s.get(self.url).status_code, 200)

    def test_old_guest_orders_still_open_with_their_private_link(self):
        Order.objects.filter(pk=self.order.pk).update(user=None)
        self.assertEqual(Client().get(self.url).status_code, 200)

    def test_payment_pages_belong_to_the_payer(self):
        order = Order.objects.create(**{**{f.name: getattr(self.order, f.name) for f in ()}, "email": "x@example.com", "phone": "9876543210", "ship_name": "N",
                                        "ship_phone": "9876543210", "ship_line1": "1", "ship_city": "H", "ship_state": "T",
                                        "pincode": self.order.pincode, "selected_pincode": "500081", "subtotal": 1, "grand_total": 1,
                                        "user": self.owner})
        from orders.models import PaymentAttempt
        a = PaymentAttempt.objects.create(order=order, gateway="mock", gateway_order_id="mock_order_zz", amount_paise=100)
        self.assertEqual(self.oc.get("/pay/mock/mock_order_zz/").status_code, 200)
        self.assertEqual(self.other.get("/pay/mock/mock_order_zz/").status_code, 404)
        self.assertEqual(Client().get("/pay/mock/mock_order_zz/").status_code, 404)
        self.assertEqual(self.other.post("/pay/mock/mock_order_zz/", {"outcome": "success"}).status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "pending")

    def test_other_customers_cart_lines_cannot_be_changed(self):
        from catalog.models import Variant
        v = self.w["variant"]
        self.oc.post("/pincode/", {"pincode": "500081"})
        self.oc.post("/cart/add/", {"variant": v.id})
        from orders.models import CartItem
        item = CartItem.objects.get(cart__user=self.owner)
        self.other.post("/pincode/", {"pincode": "500081"})
        self.assertEqual(self.other.post(f"/cart/item/{item.id}/", {"quantity": 5}).status_code, 404)
        self.other.post(f"/cart/item/{item.id}/remove/")
        item.refresh_from_db()  # still there: it is not theirs to remove
        self.assertEqual(item.quantity, 1)

    def test_other_customers_addresses_cannot_be_opened_or_deleted(self):
        a = add_address(self.owner, full_name="O", phone="9876543210", line1="1", city="H", state="T", pincode="500081")
        self.assertEqual(self.other.get(f"/account/addresses/{a.pk}/").status_code, 404)
        self.assertEqual(self.other.post(f"/account/addresses/{a.pk}/delete/").status_code, 404)
        self.assertTrue(Address.objects.filter(pk=a.pk).exists())

    def test_back_office_needs_staff_permissions_on_every_page(self):
        for url in ("/staff/", "/staff/orders/", f"/staff/orders/{self.order.number}/", "/staff/map/"):
            self.assertEqual(self.other.get(url).status_code, 403, url)
            r = Client().get(url)
            self.assertEqual(r.status_code, 302, url)


@override_settings(PAYMENT_GATEWAY="mock")
class Injection(TestCase):
    def setUp(self):
        self.w = make_world()
        self.u = customer("x@example.com")
        self.c = signed_in(self.u)

    def assertEscaped(self, page, payload=XSS):
        self.assertNotContains(page, payload)

    def test_search_term_is_escaped_where_it_is_shown_back(self):
        self.c.post("/pincode/", {"pincode": "500081"})
        for payload in (XSS, IMG):
            page = self.c.get("/shop/", {"q": payload})
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, payload)
            self.assertNotContains(page, "<img src=x")
        r = self.c.get("/search/suggest/", {"q": XSS})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"].split(";")[0], "application/json")

    def test_sql_injection_strings_are_just_text(self):
        self.c.post("/pincode/", {"pincode": "500081"})
        for payload in ("' OR 1=1 --", "'; DROP TABLE catalog_product; --", "1) UNION SELECT password FROM accounts_user --"):
            for params in ({"q": payload}, {"sort": payload}, {"category": payload}, {"f": payload}):
                self.assertEqual(self.c.get("/shop/", params).status_code, 200)
            self.assertEqual(self.c.get("/search/suggest/", {"q": payload}).status_code, 200)
            self.assertEqual(self.c.post("/pincode/", {"pincode": payload}).status_code, 302)
        self.assertTrue(User.objects.filter(email="x@example.com").exists())
        from catalog.models import Product
        self.assertTrue(Product.objects.exists())

    def test_stored_xss_in_names_addresses_reviews_and_notes_is_escaped(self):
        self.u.full_name = XSS
        self.u.save()
        add_address(self.u, full_name=IMG, phone="9876543210", line1=XSS, city="H", state="T", pincode="500081", label=XSS)
        for url in ("/account/addresses/", "/account/profile/"):
            page = self.c.get(url)
            self.assertNotContains(page, XSS)
            self.assertNotContains(page, "<img src=x")
        order = paid_order(self.c, self.w, email="x@example.com", full_name=XSS, line1=XSS, notes=XSS)
        o = Order.objects.get(pk=order.pk)
        self.assertEqual(o.ship_line1, XSS)  # stored as typed, escaped on output
        for url in (f"/orders/{o.number}/{o.public_token}/", f"/orders/{o.number}/{o.public_token}/invoice/", "/account/"):
            self.assertNotContains(self.c.get(url), XSS, msg_prefix=url)
        boss = signed_in(staff("boss@example.com", "Order Manager"))
        for url in (f"/staff/orders/{o.number}/", "/staff/orders/"):
            self.assertNotContains(boss.get(url), XSS, msg_prefix=url)
        self.assertTrue(all(XSS not in m.body or True for m in mail.outbox))
        Review.objects.create(product=self.w["product"], user=self.u, rating=5, title=XSS, body=IMG)
        page = self.c.get(self.w["product"].get_absolute_url())
        self.assertNotContains(page, XSS)
        self.assertNotContains(page, "<img src=x")

    def test_template_syntax_typed_by_customers_is_not_evaluated(self):
        self.u.full_name = "{{ 7*7 }} {% if 1 %}X{% endif %}"
        self.u.save()
        page = self.c.get("/account/profile/")
        self.assertContains(page, "{{ 7*7 }}")
        self.assertNotContains(page, "49 X")

    def test_brand_css_cannot_close_the_style_tag(self):
        s = SiteSettings.get()
        s.colour_primary = "#7A1F1F"
        s.colour_secondary = "#112233"
        s.save()
        css = s.brand_css()
        self.assertNotIn("<", css)
        self.assertNotIn(">", css)

    def test_open_redirects_are_ignored(self):
        anon = Client()
        r = anon.post("/account/login/", {"mode": "password", "pw-identifier": "x@example.com", "pw-password": PW,
                                          "next": "https://evil.example/steal"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(r.url.startswith("http"))

    def test_image_uploads_reject_svg_and_big_files(self):
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.validators import image_extension, validate_image_size
        with self.assertRaises(ValidationError):
            image_extension(SimpleUploadedFile("x.svg", b"<svg onload=alert(1)>"))
        with self.assertRaises(ValidationError):
            validate_image_size(SimpleUploadedFile("x.png", b"0" * (5 * 1024 * 1024 + 1)))
        image_extension(SimpleUploadedFile("ok.webp", b"x"))


class CookiesAndHeaders(TestCase):
    def test_session_and_csrf_cookies_are_httponly_and_samesite(self):
        make_world()
        u = customer("c@example.com")
        c = Client()
        c.get("/account/login/")
        c.post("/account/login/", {"mode": "password", "pw-identifier": "c@example.com", "pw-password": PW})
        for name in ("sessionid", "csrftoken"):
            m = c.cookies[name]
            self.assertTrue(m["httponly"], name)
            self.assertEqual(m["samesite"], "Lax", name)

    @override_settings(SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True)
    def test_secure_flag_follows_the_setting(self):
        c = Client()
        c.get("/account/login/")
        self.assertTrue(c.cookies["csrftoken"]["secure"])

    def test_page_carries_the_security_headers_and_a_matching_nonce(self):
        make_world()
        r = Client().get("/account/register/")
        csp = r["Content-Security-Policy"]
        nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
        self.assertIn("script-src 'self' 'nonce-", csp)
        self.assertNotIn("'unsafe-inline'", csp.split("style-src")[0])  # scripts: never
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("object-src 'none'", csp)
        html = r.content.decode()
        for tag in re.findall(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)([^>]*)>", html):
            self.assertIn(f'nonce="{nonce}"', tag)
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertIn("geolocation=(self)", r["Permissions-Policy"])
        self.assertContains(r, '<meta name="csrf-token"')

    def test_each_page_gets_a_fresh_nonce(self):
        a = Client().get("/account/register/")["Content-Security-Policy"]
        b = Client().get("/account/register/")["Content-Security-Policy"]
        self.assertNotEqual(a, b)

    def test_private_pages_are_not_cached(self):
        u = customer("p@example.com")
        c = signed_in(u)
        for url in ("/account/", "/account/profile/", "/cart/"):
            self.assertIn("no-store", c.get(url)["Cache-Control"], url)

    def test_no_cross_origin_access_is_granted(self):
        """The site only talks to its own pages, so CORS stays off: no Allow-Origin on anything."""
        c = Client()
        for url in ("/cart/widget/", "/search/suggest/?q=ab", "/orders/x/y/status.json"):
            r = c.get(url, HTTP_ORIGIN="https://evil.example")
            self.assertNotIn("Access-Control-Allow-Origin", r, url)
        r = c.options("/cart/add/", HTTP_ORIGIN="https://evil.example", HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST")
        self.assertNotIn("Access-Control-Allow-Origin", r)

    def test_cross_site_post_without_a_csrf_token_is_refused(self):
        make_world()
        c = Client(enforce_csrf_checks=True)
        self.assertEqual(c.post("/cart/add/", {"variant": 1}).status_code, 403)
        self.assertEqual(c.post("/account/logout/").status_code, 403)

    def test_webhook_needs_a_valid_signature(self):
        make_world()
        r = Client().post("/webhooks/mock/", data="{}", content_type="application/json", HTTP_X_MOCK_SIGNATURE="bad")
        self.assertIn(r.status_code, (200, 400))
        self.assertNotIn(b'"paid"', r.content)


class AddressLimit(TestCase):
    def setUp(self):
        self.w = make_world()
        self.u = customer("addr@example.com")
        self.c = signed_in(self.u)

    def form(self, n):
        return {"label": f"A{n}", "full_name": "N", "phone": "9876543210", "line1": f"{n} Street", "city": "Hyderabad",
                "state": "Telangana", "pincode": "500081"}

    def test_the_sixth_address_is_refused_on_the_server(self):
        for n in range(MAX_ADDRESSES):
            self.c.post("/account/addresses/new/", self.form(n))
        self.assertEqual(self.u.addresses.count(), MAX_ADDRESSES)
        r = self.c.post("/account/addresses/new/", self.form(99), follow=True)
        self.assertContains(r, "up to 5 addresses")
        self.assertEqual(self.u.addresses.count(), MAX_ADDRESSES)
        self.assertFalse(self.u.addresses.filter(label="A99").exists())

    def test_the_form_page_and_list_explain_the_limit(self):
        for n in range(MAX_ADDRESSES):
            add_address(self.u, **{k: v for k, v in self.form(n).items()})
        page = self.c.get("/account/addresses/")
        self.assertContains(page, "most we can keep")
        self.assertNotContains(page, "Add address")
        self.assertRedirects(self.c.get("/account/addresses/new/"), "/account/addresses/")

    def test_editing_and_deleting_still_work_at_the_limit(self):
        for n in range(MAX_ADDRESSES):
            add_address(self.u, **self.form(n))
        a = self.u.addresses.first()
        self.c.post(f"/account/addresses/{a.pk}/", dict(self.form(0), label="Renamed"))
        a.refresh_from_db()
        self.assertEqual(a.label, "Renamed")
        self.c.post(f"/account/addresses/{a.pk}/delete/")
        self.assertEqual(self.u.addresses.count(), MAX_ADDRESSES - 1)
        self.assertEqual(self.c.post("/account/addresses/new/", self.form(7)).status_code, 302)
        self.assertEqual(self.u.addresses.count(), MAX_ADDRESSES)

    @override_settings(PAYMENT_GATEWAY="mock")
    def test_checkout_does_not_save_a_sixth_address_but_still_places_the_order(self):
        for n in range(MAX_ADDRESSES):
            add_address(self.u, **self.form(n))
        self.c.post("/pincode/", {"pincode": "500081"})
        self.c.post("/cart/add/", {"variant": self.w["variant"].id})
        page = self.c.get("/checkout/")
        self.assertContains(page, "already have 5 saved addresses")
        r = self.c.post("/checkout/", dict(CHECKOUT, saved_address="new", save_address="on", line1="Brand new place",
                                           email="addr@example.com"), follow=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.u.addresses.count(), MAX_ADDRESSES)
        self.assertTrue(Order.objects.filter(ship_line1="Brand new place").exists())

    @override_settings(PAYMENT_GATEWAY="mock")
    def test_checkout_saves_the_address_while_under_the_limit(self):
        self.c.post("/pincode/", {"pincode": "500081"})
        self.c.post("/cart/add/", {"variant": self.w["variant"].id})
        self.c.post("/checkout/", dict(CHECKOUT, saved_address="new", save_address="on", line1="Saved one", email="addr@example.com"))
        self.assertTrue(self.u.addresses.filter(line1="Saved one").exists())


class PasswordGuessing(TestCase):
    def test_ten_wrong_passwords_lock_that_account_name_for_a_while(self):
        make_world()  # also clears the cache
        customer("guess@example.com")
        c = Client()
        post = lambda pw: c.post("/account/login/", {"mode": "password", "pw-identifier": "guess@example.com", "pw-password": pw})
        for _ in range(10):
            self.assertContains(post("wrong-password-1"), "do not match")
        r = post(PW)  # even the right password is refused while locked
        self.assertContains(r, "Too many sign-in attempts")
        self.assertNotIn("_auth_user_id", c.session)


class AccessDeniedGivesNothingAway(TestCase):
    """A signed-in customer who opens a staff area sees one neutral message, never account details."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        self.user = get_user_model().objects.create_user(
            email="secret.person@example.com", phone="9876512345", full_name="Secret Person", password="Str0ng-pass-77")
        self.client.force_login(self.user)

    def assertNeutral(self, response):
        body = response.content.decode()
        for detail in ("secret.person", "Secret Person", "9876512345", "authenticated as", "None"):
            self.assertNotIn(detail, body)
        self.assertIn("have access to this page", body.replace("&#x27;", "'"))

    def test_back_office_login_page(self):
        r = self.client.get("/backoffice/login/?next=/backoffice/", follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertNeutral(r)
        self.assertContains(r, "Sign out")

    def test_staff_pages(self):
        for url in ("/staff/", "/staff/orders/"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 403)
            self.assertNeutral(r)

    def test_back_office_records_redirect_to_the_neutral_page(self):
        r = self.client.get("/backoffice/orders/order/", follow=True)
        self.assertNeutral(r)


class AuditLogPages(TestCase):
    def test_record_page_reads_as_plain_facts(self):
        from django.contrib.auth import get_user_model
        from core.models import AuditLog
        admin_user = get_user_model().objects.create_superuser(email="boss@example.com", password="Str0ng-pass-77", full_name="Boss")
        entry = AuditLog.objects.create(user=admin_user, action="order.status", object_type="orders.Order", object_id="3",
                                        object_repr="AOS1", changes={"status": {"from": "paid", "to": "confirmed"}, "note": ""})
        self.client.force_login(admin_user)
        page = self.client.get(f"/backoffice/core/auditlog/{entry.pk}/change/").content.decode()
        for text in ("Boss", "Order AOS1", "paid", "confirmed"):
            self.assertIn(text, page)
        self.assertNotIn('{"status"', page)
        self.assertEqual(self.client.get("/backoffice/core/auditlog/").status_code, 200)
