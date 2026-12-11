"""Create a handful of paid demo orders spread over active PIN codes (development only)."""
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from catalog.models import Variant
from catalog.services import offers_for_variants, pin_info
from locations.models import PinCode
from orders import lifecycle, payments, services
from orders.models import OrderStatus
from orders.pricing import compute

NAMES = ["Sravani", "Venkat", "Lakshmi", "Kiran", "Anusha", "Ramesh", "Divya", "Suresh", "Padma", "Harish", "Bhavana", "Naveen"]


class Command(BaseCommand):
    help = "Create demo orders (uses the mock gateway)."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=14)

    def handle(self, count, **opts):
        if settings.PAYMENT_GATEWAY != "mock":
            raise CommandError("Only with PAYMENT_GATEWAY=mock.")
        rnd = random.Random(7)
        pins = list(PinCode.objects.filter(status="active"))
        made = 0
        for n in range(count):
            pin = rnd.choice(pins)
            pinfo = pin_info(pin.code)
            variants = list(Variant.objects.filter(is_active=True).select_related("product__category"))
            offers = offers_for_variants(variants, pinfo)
            ok = [v for v in variants if offers[v.id].available and offers[v.id].stock > 3]
            picks = rnd.sample(ok, k=min(len(ok), rnd.randint(1, 3)))
            totals = compute([(v, rnd.randint(1, 2), None) for v in picks], pinfo)
            name = NAMES[n % len(NAMES)]
            slot = pin.slots.filter(is_active=True).order_by("?").first() if pin.offers_slots else None
            order = services.create_order(
                totals=totals, pinfo=pinfo, contact={"email": f"{name.lower()}@example.com", "phone": f"98{rnd.randint(10000000, 99999999)}"},
                address={"full_name": name, "phone": f"9{rnd.randint(100000000, 999999999)}", "line1": f"House {rnd.randint(1, 200)}",
                         "line2": f"{pin.area_name} main road", "city": pin.city,
                         "state": "Telangana" if pin.city == "Hyderabad" else "Andhra Pradesh", "pincode": pin.code},
                slot=slot, express=(n % 7 == 0), payment_method="upi")
            attempt, _ = payments.start_payment(order)
            body = payments.build_mock_event(attempt, "success")
            payments.process_event(gateway_name="mock", body=body, signature=payments.sign(body, settings.MOCK_WEBHOOK_SECRET),
                                   event_id=f"seed-{order.number}", secret=settings.MOCK_WEBHOOK_SECRET)
            order.refresh_from_db()
            if n % 4 != 0:
                lifecycle.change_status(order, OrderStatus.CONFIRMED, actor="demo")
            if n % 4 == 2:
                lifecycle.change_status(order, OrderStatus.PACKED, actor="demo")
            made += 1
        self.stdout.write(self.style.SUCCESS(f"Created {made} demo orders."))
