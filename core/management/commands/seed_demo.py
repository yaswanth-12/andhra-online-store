"""Load demo data so the store can be tried end to end.

PIN codes, prices, GST rates, holidays and the store address below are PLACEHOLDERS:
the real values are open items in SRS Section 13 and must be entered by the business.
"""
import datetime
import os
import secrets
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from accounts.models import User
from catalog.models import Category, DietaryTag, Product, ProductAvailability, ProductImage, StockBatch, Variant
from core.models import Holiday, SiteSettings, StockLocation
from core.roles import sync_roles
from locations.models import DeliverySlot, PinCode, PinGroup
from orders.models import Coupon

CATEGORIES = [
    # name, gst %, perishable default (B4.8 proposed defaults), HSN placeholder
    ("Snacks", "5", True, "2106"),
    ("Pickles", "5", True, "2001"),
    ("Dal and Pulses", "5", False, "0713"),
    ("Rice and Grains", "5", False, "1006"),
    ("Spices and Masalas", "5", False, "0910"),
    ("Everyday Essentials", "5", False, "1508"),
]

TAGS = ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"]

# name, category, spice, tags, featured, description, ingredients, allergens, shelf life, variants [(label, grams, price, mrp)]
PRODUCTS = [
    ("Chekkalu", "Snacks", 2, ["Vegetarian", "No onion or garlic"], True,
     "Crisp rice-flour crackers with chana dal, curry leaves and green chilli, made the Godavari way.",
     "Rice flour, chana dal, groundnut oil, green chilli, curry leaves, cumin, salt", "None declared", "45 days",
     [("200 g", 200, "149", "169"), ("400 g", 400, "279", None)]),
    ("Murukulu", "Snacks", 1, ["Vegetarian", "No onion or garlic"], True,
     "Spiral rice and urad dal murukku, slow fried for a light crunch.",
     "Rice flour, urad dal flour, sesame, butter, ajwain, groundnut oil, salt", "Sesame, milk", "45 days",
     [("200 g", 200, "139", None), ("400 g", 400, "259", None)]),
    ("Karam Boondi", "Snacks", 3, ["Vegetarian"], False,
     "Spicy gram-flour boondi tossed with peanuts, garlic and curry leaves.",
     "Gram flour, groundnuts, garlic, red chilli, curry leaves, groundnut oil, salt", "Peanuts", "30 days",
     [("250 g", 250, "129", None)]),
    ("Chegodilu", "Snacks", 2, ["Vegetarian", "Vegan"], False,
     "Ring-shaped rice snacks with moong dal and sesame.",
     "Rice flour, moong dal, sesame, chilli, groundnut oil, salt", "Sesame", "45 days",
     [("200 g", 200, "139", None)]),
    ("Ribbon Pakodi", "Snacks", 1, ["Vegetarian", "Vegan"], False,
     "Flat ribbon-shaped gram flour crisps.", "Gram flour, rice flour, chilli, groundnut oil, salt", "None declared", "45 days",
     [("250 g", 250, "129", None)]),
    ("Sunnundalu", "Snacks", 0, ["Vegetarian", "No onion or garlic", "Gluten free"], True,
     "Roasted urad dal laddus with jaggery and pure ghee.", "Urad dal, jaggery, ghee, cardamom", "Milk", "20 days",
     [("250 g", 250, "229", None), ("500 g", 500, "429", "459")]),
    ("Pootharekulu", "Snacks", 0, ["Vegetarian", "No onion or garlic"], True,
     "Paper-thin rice starch sheets layered with ghee, sugar and dry fruits, from Atreyapuram.",
     "Rice starch, ghee, sugar, cashew, almond", "Milk, tree nuts", "15 days",
     [("10 pieces", 200, "299", None)]),
    ("Avakaya Mango Pickle", "Pickles", 3, ["Vegetarian", "Vegan", "No onion or garlic"], True,
     "Classic Andhra cut-mango pickle with mustard, red chilli and cold-pressed gingelly oil.",
     "Raw mango, mustard powder, red chilli powder, gingelly oil, salt, fenugreek", "Mustard, sesame", "12 months",
     [("250 g", 250, "199", None), ("500 g", 500, "369", "399"), ("1 kg", 1000, "699", None)]),
    ("Gongura Pickle", "Pickles", 3, ["Vegetarian", "Vegan"], True,
     "Tangy sorrel-leaf pickle, the pride of Andhra kitchens.",
     "Gongura leaves, red chilli, garlic, gingelly oil, fenugreek, salt", "Sesame", "6 months",
     [("250 g", 250, "189", None), ("500 g", 500, "349", None)]),
    ("Tomato Pachadi", "Pickles", 2, ["Vegetarian", "Vegan", "Gluten free"], False,
     "Sun-ripened tomato pickle with tamarind and roasted spices.",
     "Tomato, tamarind, red chilli, gingelly oil, mustard, fenugreek, garlic, salt", "Mustard, sesame", "6 months",
     [("250 g", 250, "169", None)]),
    ("Nimmakaya Lemon Pickle", "Pickles", 2, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Juicy lemon pieces in a spiced oil base.", "Lemon, red chilli, mustard, gingelly oil, salt", "Mustard, sesame", "12 months",
     [("250 g", 250, "169", None)]),
    ("Allam Ginger Pickle", "Pickles", 2, ["Vegetarian", "Vegan"], False,
     "Sweet, sour and spicy ginger pickle with jaggery and tamarind.",
     "Ginger, tamarind, jaggery, red chilli, gingelly oil, garlic, salt", "Sesame", "6 months",
     [("250 g", 250, "179", None)]),
    ("Toor Dal", "Dal and Pulses", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Unpolished kandi pappu, cleaned and sorted by hand.", "Toor dal", "None declared", "9 months",
     [("500 g", 500, "99", None), ("1 kg", 1000, "189", None)]),
    ("Moong Dal", "Dal and Pulses", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Split yellow pesara pappu.", "Moong dal", "None declared", "9 months",
     [("500 g", 500, "89", None), ("1 kg", 1000, "169", None)]),
    ("Urad Dal Gota", "Dal and Pulses", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Whole white minapa gundlu for idli and dosa batter.", "Urad dal", "None declared", "9 months",
     [("500 g", 500, "109", None), ("1 kg", 1000, "209", None)]),
    ("Sona Masoori Rice", "Rice and Grains", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], True,
     "Aged Sona Masoori rice from the Krishna delta.", "Rice", "None declared", "12 months",
     [("5 kg", 5000, "449", "499"), ("10 kg", 10000, "869", None)]),
    ("Korralu Foxtail Millet", "Rice and Grains", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Polished foxtail millet, a light everyday grain.", "Foxtail millet", "None declared", "6 months",
     [("1 kg", 1000, "149", None)]),
    ("Kandi Podi", "Spices and Masalas", 2, ["Vegetarian", "Vegan", "No onion or garlic"], True,
     "Roasted toor dal 'gun powder' to mix with hot rice and ghee.", "Toor dal, chana dal, red chilli, cumin, salt", "None declared", "4 months",
     [("200 g", 200, "129", None)]),
    ("Karivepaku Podi", "Spices and Masalas", 2, ["Vegetarian", "Vegan"], False,
     "Curry leaf powder with urad dal and garlic.", "Curry leaves, urad dal, chana dal, red chilli, garlic, salt", "None declared", "4 months",
     [("200 g", 200, "119", None)]),
    ("Guntur Chilli Powder", "Spices and Masalas", 4, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Fiery stone-ground Guntur red chilli.", "Red chilli", "None declared", "9 months",
     [("250 g", 250, "119", None), ("500 g", 500, "219", None)]),
    ("Sambar Powder", "Spices and Masalas", 2, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Home-style sambar masala.", "Coriander, red chilli, chana dal, toor dal, fenugreek, cumin, pepper, curry leaves, turmeric", "None declared", "6 months",
     [("200 g", 200, "99", None)]),
    ("Cold Pressed Groundnut Oil", "Everyday Essentials", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Wood-pressed groundnut oil.", "Groundnut", "Peanuts", "6 months",
     [("1 litre", 920, "329", None)]),
    ("Tamarind", "Everyday Essentials", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Deseeded chintapandu from Anantapur.", "Tamarind", "None declared", "12 months",
     [("500 g", 500, "149", None)]),
    ("Organic Jaggery", "Everyday Essentials", 0, ["Vegetarian", "Vegan", "No onion or garlic", "Gluten free"], False,
     "Chemical-free jaggery blocks.", "Sugarcane", "None declared", "9 months",
     [("1 kg", 1000, "139", None)]),
]

CENTROIDS = {
    "500081": ("17.448300", "78.391500"), "500032": ("17.440100", "78.348900"), "500084": ("17.460000", "78.364000"),
    "500033": ("17.432500", "78.407100"), "500034": ("17.415600", "78.434700"), "500072": ("17.484900", "78.413800"),
    "500060": ("17.368800", "78.524700"), "500008": ("17.383300", "78.401100"), "520010": ("16.499600", "80.656000"),
    "520008": ("16.492500", "80.664500"), "520001": ("16.517500", "80.611500"), "520002": ("16.512000", "80.629000"),
}

PINS = [
    # code, city, area, group, status, charge, free threshold, slots
    ("500081", "Hyderabad", "Madhapur", "Hyderabad West", "active", "40", "499", True),
    ("500032", "Hyderabad", "Gachibowli", "Hyderabad West", "active", "40", "499", True),
    ("500084", "Hyderabad", "Kondapur", "Hyderabad West", "active", "40", "499", False),
    ("500033", "Hyderabad", "Jubilee Hills", "Hyderabad Central", "active", "50", "599", True),
    ("500034", "Hyderabad", "Banjara Hills", "Hyderabad Central", "active", "50", "599", False),
    ("500072", "Hyderabad", "Kukatpally", "Hyderabad West", "coming_soon", "40", "499", False),
    ("500060", "Hyderabad", "Dilsukhnagar", "Hyderabad East", "coming_soon", "50", "599", False),
    ("500008", "Hyderabad", "Golconda", "Hyderabad Central", "inactive", "50", "599", False),
    ("520010", "Vijayawada", "Benz Circle", "Vijayawada", "active", "30", "399", True),
    ("520008", "Vijayawada", "Patamata", "Vijayawada", "active", "30", "399", False),
    ("520001", "Vijayawada", "One Town", "Vijayawada", "active", "30", "399", False),
    ("520002", "Vijayawada", "Governorpet", "Vijayawada", "coming_soon", "30", "399", False),
]


class Command(BaseCommand):
    help = "Load demo catalogue, PIN codes, stock, coupons, roles and an admin user."

    @transaction.atomic
    def handle(self, *args, **opts):
        s = SiteSettings.get()
        s.store_name = "Andhra Online Store"
        s.central_store_address = "PLACEHOLDER central store address, Hyderabad (SRS open item 1)"
        s.central_store_lat, s.central_store_lng = Decimal("17.448300"), Decimal("78.390800")
        s.express_enabled = True
        s.express_charge = Decimal("60")
        s.save()

        central = StockLocation.central()
        for d, n in [("2026-12-25", "Christmas"), ("2027-01-14", "Sankranti"), ("2027-01-15", "Kanuma"), ("2027-01-26", "Republic Day")]:
            Holiday.objects.get_or_create(date=d, defaults={"name": n})

        groups = {}
        for code, city, area, gname, status, charge, free, slots in PINS:
            groups.setdefault(gname, PinGroup.objects.get_or_create(name=gname, defaults={"city": city})[0])
            pin, _ = PinCode.objects.update_or_create(code=code, defaults={
                "city": city, "area_name": area, "group": groups[gname], "status": status,
                "delivery_charge": Decimal(charge), "free_delivery_threshold": Decimal(free), "offers_slots": slots,
                "centroid_lat": Decimal(CENTROIDS[code][0]), "centroid_lng": Decimal(CENTROIDS[code][1]),
            })
            if slots and not pin.slots.exists():
                DeliverySlot.objects.create(pincode=pin, label="Morning, 9 AM to 12 PM", start_time=datetime.time(9), end_time=datetime.time(12))
                DeliverySlot.objects.create(pincode=pin, label="Afternoon, 12 PM to 4 PM", start_time=datetime.time(12), end_time=datetime.time(16))
                DeliverySlot.objects.create(pincode=pin, label="Evening, 4 PM to 8 PM", start_time=datetime.time(16), end_time=datetime.time(20))

        cats = {}
        for i, (name, gst, perishable, hsn) in enumerate(CATEGORIES):
            cats[name], _ = Category.objects.update_or_create(slug=slugify(name), defaults={
                "name": name, "gst_rate": Decimal(gst), "is_perishable_default": perishable, "hsn_code": hsn, "sort_order": i,
            })
        tags = {t: DietaryTag.objects.get_or_create(slug=slugify(t), defaults={"name": t})[0] for t in TAGS}

        today = timezone.localdate()
        for name, cat, spice, tag_names, featured, desc, ingr, allergens, shelf, variants in PRODUCTS:
            category = cats[cat]
            p, created = Product.objects.update_or_create(slug=slugify(name), defaults={
                "name": name, "category": category, "spice_level": spice, "is_featured": featured,
                "short_description": desc.split(".")[0] + ".", "description": desc, "ingredients": ingr,
                "allergens": allergens, "shelf_life": shelf,
                "storage_instructions": "Store in a cool, dry place. Use a dry spoon. Keep the lid tightly closed."
                if cat == "Pickles" else "Store in a cool, dry place away from sunlight. Keep in an airtight container after opening.",
            })
            p.dietary_tags.set([tags[t] for t in tag_names])
            if not p.images.exists():
                ProductImage.objects.create(product=p, image_url=f"img/placeholders/{category.slug}-pack.svg", alt_text=f"{name} pack", sort_order=0)
                ProductImage.objects.create(product=p, image_url=f"img/placeholders/{category.slug}-lifestyle.svg", alt_text=f"{name} served at home", is_lifestyle=True, sort_order=1)
            for j, (label, grams, price, mrp) in enumerate(variants):
                sku = f"{slugify(name)[:20].upper()}-{slugify(label).upper()}"
                v, _ = Variant.objects.update_or_create(sku=sku, defaults={
                    "product": p, "label": label, "weight_grams": grams, "price": Decimal(price),
                    "mrp": Decimal(mrp) if mrp else None, "sort_order": j,
                })
                if not v.batches.exists():
                    shelf_days = 20 if category.is_perishable_default else 180
                    qty = 0 if name == "Korralu Foxtail Millet" else 60
                    StockBatch.objects.create(variant=v, location=central, batch_code=f"B{today:%y%m}-01", quantity=qty,
                                              manufactured_on=today, best_before=today + datetime.timedelta(days=shelf_days))

        # Availability exceptions (B4.3) and location pricing (B4.5), for demonstration.
        poot = Product.objects.get(slug="pootharekulu")
        ProductAvailability.objects.get_or_create(product=poot, variant=None, pin_group=groups["Vijayawada"], defaults={"is_available": False})
        rice5 = Variant.objects.get(sku="SONA-MASOORI-RICE-5-KG")
        ProductAvailability.objects.get_or_create(product=rice5.product, variant=rice5, pin_group=groups["Vijayawada"], defaults={"price_override": Decimal("429")})
        gongura = Product.objects.get(slug="gongura-pickle")
        ProductAvailability.objects.get_or_create(product=gongura, variant=None, pincode=PinCode.objects.get(code="500034"), defaults={"is_available": False})

        Coupon.objects.get_or_create(code="WELCOME10", defaults={"kind": Coupon.PERCENT, "value": Decimal("10"), "max_discount": Decimal("100"), "min_order_value": Decimal("299"), "description": "10% off your first order, up to Rs 100"})
        Coupon.objects.get_or_create(code="FLAT50", defaults={"kind": Coupon.FLAT, "value": Decimal("50"), "min_order_value": Decimal("499"), "description": "Rs 50 off orders above Rs 499"})
        c, created = Coupon.objects.get_or_create(code="PICKLE3", defaults={"kind": Coupon.BXGY, "buy_quantity": 2, "get_quantity": 1, "description": "Buy 2 pickle jars, get 1 free"})
        if created:
            c.categories.add(cats["Pickles"])

        sync_roles()
        email = os.environ.get("ADMIN_EMAIL", "admin@example.com")
        if not User.objects.filter(email=email).exists():
            pw = os.environ.get("ADMIN_PASSWORD") or secrets.token_urlsafe(12)
            User.objects.create_superuser(email=email, password=pw, full_name="Store Admin")
            self.stdout.write(self.style.WARNING(f"Admin user {email} created with password: {pw}"))
        from django.contrib.auth.models import Group

        staff_pw = os.environ.get("ADMIN_PASSWORD") or secrets.token_urlsafe(12)
        for mail, name, role in [("orders@example.com", "Order Manager Demo", "Order Manager"),
                                 ("products@example.com", "Product Manager Demo", "Product Manager"),
                                 ("accounts@example.com", "Accountant Demo", "Accountant or Viewer"),
                                 ("support@example.com", "Support Demo", "Support Staff"),
                                 ("ravi.driver@example.com", "Ravi (delivery)", "Delivery Staff"),
                                 ("lakshmi.driver@example.com", "Lakshmi (delivery)", "Delivery Staff")]:
            if not User.objects.filter(email=mail).exists():
                u = User.objects.create_user(email=mail, password=staff_pw, full_name=name, is_staff=True)
                u.groups.add(Group.objects.get(name=role))
                self.stdout.write(f"Staff user {mail} ({role}) password: {staff_pw}")
        from catalog.search_aliases import ALIASES

        for slug, terms in ALIASES.items():
            Product.objects.filter(slug=slug, search_terms="").update(search_terms=terms)
        self.stdout.write(self.style.SUCCESS("Demo data loaded. PIN codes, prices, GST rates and holidays are placeholders."))
