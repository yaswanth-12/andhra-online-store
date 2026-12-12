from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from accounts.models import Favourite
from core.templatetags.store import inr
from core.utils import safe_next
from locations.session import current_pin
from orders.models import OrderItem, OrderStatus

from . import search
from .models import Category, DietaryTag, Product, Review, SpiceLevel, Variant
from .services import offers_for_products, offers_for_variants

SORTS = {
    "relevance": ("Best match", None),
    "popular": ("Featured", ["-is_featured", "name"]),
    "name": ("Name A-Z", ["name"]),
    "price_low": ("Price: low to high", None),
    "price_high": ("Price: high to low", None),
    "new": ("Newest", ["-created_at"]),
}


def _decimal(value):
    try:
        return Decimal(value) if value not in (None, "") else None
    except InvalidOperation:
        return None


def product_list(request):
    pinfo = current_pin(request)
    qs = Product.objects.visible().select_related("category").prefetch_related("variants", "images", "dietary_tags")

    q = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "")
    pack = request.GET.get("pack", "")
    spice = request.GET.getlist("spice")
    tags = request.GET.getlist("tag")
    price_min = _decimal(request.GET.get("min"))
    price_max = _decimal(request.GET.get("max"))
    # "Available in my PIN code" is on by default (A3.4). The hidden "f" marks a submitted filter form.
    submitted = "f" in request.GET
    only_available = request.GET.get("available") == "1" if submitted else True
    sort = request.GET.get("sort") or ("relevance" if q else "popular")
    if sort not in SORTS or (sort == "relevance" and not q):
        sort = "popular"

    category = None
    if category_slug:
        category = Category.objects.filter(slug=category_slug).first()
        if category:
            qs = qs.filter(category=category)
    ranked, spelling, corrected = [], "", False
    if q:
        # Spelling-tolerant search (catalog/search.py): Telugu spelling variants, other names and typos.
        ranked, _scores, spelling = search.search(q)
        corrected = bool(ranked) and bool(spelling)
        qs = qs.filter(id__in=ranked)
    if pack:
        qs = qs.filter(variants__label=pack, variants__is_active=True).distinct()
    if spice:
        levels = [int(s) for s in spice if s.isdigit()]
        qs = qs.filter(Q(spice_level__in=levels) | Q(variants__spice_level__in=levels)).distinct()
    if tags:
        for t in tags:
            qs = qs.filter(dietary_tags__slug=t)
        qs = qs.distinct()
    if SORTS[sort][1]:
        qs = qs.order_by(*SORTS[sort][1])

    products = list(qs)
    if sort == "relevance":
        rank = {pid: i for i, pid in enumerate(ranked)}
        products.sort(key=lambda p: rank.get(p.id, len(rank)))
    offers = offers_for_products(products, pinfo)

    # Price filtering and sorting use the price for the selected PIN code.
    if price_min is not None or price_max is not None:
        def in_range(p):
            price = offers[p.id].from_price if offers[p.id].from_price is not None else min((v.price for v in p.variants.all()), default=None)
            if price is None:
                return False
            return (price_min is None or price >= price_min) and (price_max is None or price <= price_max)
        products = [p for p in products if in_range(p)]
    if sort in ("price_low", "price_high"):
        products.sort(key=lambda p: offers[p.id].from_price or Decimal("0"), reverse=sort == "price_high")

    hidden_count = 0
    if only_available and pinfo.is_active:
        before = len(products)
        products = [p for p in products if offers[p.id].available]
        hidden_count = before - len(products)

    page = Paginator(products, 24).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(request, "catalog/list.html", {
        "page": page,
        "offers": offers,
        "category": category,
        "q": q,
        "categories": Category.objects.all(),
        "pack_sizes": sorted(set(Variant.objects.filter(is_active=True, product__is_visible=True).values_list("label", flat=True)),
                             key=lambda s: (len(s), s)),
        "spice_levels": SpiceLevel.choices,
        "tags": DietaryTag.objects.all(),
        "selected": {
            "pack": pack, "spice": spice, "tags": tags, "min": request.GET.get("min", ""), "max": request.GET.get("max", ""),
            "available": only_available, "sort": sort, "category": category_slug,
        },
        "sorts": [(k, v[0]) for k, v in SORTS.items() if k != "relevance" or q],
        "spelling": spelling,
        "corrected": corrected,
        "hidden_count": hidden_count,
        "querystring": params.urlencode(),
    })


def product_detail(request, slug):
    pinfo = current_pin(request)
    product = get_object_or_404(
        Product.objects.visible().select_related("category").prefetch_related("variants", "images", "dietary_tags", "reviews__user"),
        slug=slug,
    )
    variants = [v for v in product.variants.all() if v.is_active]
    voffers = offers_for_variants(variants, pinfo)
    offer_list = [voffers[v.id] for v in variants]
    selected = next((o for o in offer_list if o.available), offer_list[0] if offer_list else None)

    related = list(product.related_products.visible().prefetch_related("variants", "images")[:4])
    if len(related) < 4:
        extra = Product.objects.visible().filter(category=product.category).exclude(pk=product.pk).exclude(
            pk__in=[r.pk for r in related]).prefetch_related("variants", "images")[: 4 - len(related)]
        related += list(extra)
    reviews = [r for r in product.reviews.all() if r.is_approved]
    can_review = False
    has_reviewed = False
    is_favourite = False
    if request.user.is_authenticated:
        has_reviewed = any(r.user_id == request.user.id for r in product.reviews.all())
        can_review = not has_reviewed and delivered_purchase(request.user, product)
        is_favourite = Favourite.objects.filter(user=request.user, product=product).exists()

    return render(request, "catalog/detail.html", {
        "product": product,
        "offers": offer_list,
        "selected": selected,
        "any_available": any(o.available for o in offer_list),
        "related": related,
        "related_offers": offers_for_products(related, pinfo),
        "reviews": reviews,
        "can_review": can_review,
        "has_reviewed": has_reviewed,
        "is_favourite": is_favourite,
    })


def delivered_purchase(user, product):
    """True when this customer has received this product: reviews are only taken from them.
    Guest orders placed with the account's email count too."""
    if not user.is_authenticated:
        return False
    who = Q(order__user=user)
    if user.email:
        who |= Q(order__user__isnull=True, order__email__iexact=user.email)
    return OrderItem.objects.filter(who, variant__product=product, order__status=OrderStatus.DELIVERED).exists()


@login_required
@require_POST
def add_review(request, slug):
    product = get_object_or_404(Product.objects.visible(), slug=slug)
    if not delivered_purchase(request.user, product):
        messages.error(request, "You can review this product once an order with it has been delivered to you.")
        return redirect(product.get_absolute_url() + "#reviews")
    try:
        rating = int(request.POST.get("rating", "0"))
    except ValueError:
        rating = 0
    if not 1 <= rating <= 5:
        messages.error(request, "Please choose a rating from 1 to 5.")
        return redirect(product.get_absolute_url() + "#reviews")
    Review.objects.update_or_create(
        product=product, user=request.user,
        defaults={
            "rating": rating,
            "title": request.POST.get("title", "")[:120],
            "body": request.POST.get("body", "")[:4000],
            "is_verified_purchase": True,
        },
    )
    messages.success(request, "Thank you for your review.")
    return redirect(product.get_absolute_url() + "#reviews")


@login_required
@require_POST
def toggle_favourite(request, slug):
    product = get_object_or_404(Product.objects.visible(), slug=slug)
    fav = Favourite.objects.filter(user=request.user, product=product).first()
    if fav:
        fav.delete()
        messages.info(request, f"Removed {product.name} from your favourites.")
    else:
        Favourite.objects.create(user=request.user, product=product)
        messages.success(request, f"Saved {product.name} to your favourites.")
    return redirect(safe_next(request, product.get_absolute_url()))


@require_GET
def suggest(request):
    """Live search suggestions for the header search box (as the customer types)."""
    q = request.GET.get("q", "").strip()[:80]
    if len(q) < 2:
        return JsonResponse({"q": q, "products": [], "categories": [], "spelling": ""})
    ranked, _scores, spelling = search.search(q, prefix_last=True)
    ids = ranked[:6]
    products = {p.id: p for p in Product.objects.visible().filter(id__in=ids).prefetch_related("variants", "images")}
    ordered = [products[i] for i in ids if i in products]
    pinfo = current_pin(request)
    offers = offers_for_products(ordered, pinfo)
    out = []
    for p in ordered:
        o = offers[p.id]
        img = p.primary_image
        price = o.from_price if o.from_price is not None else min((v.price for v in p.variants.all() if v.is_active), default=None)
        out.append({
            "name": p.name, "url": p.get_absolute_url(), "category": p.category.name if p.category_id else "",
            "image": img.src if img else "", "price": inr(price) if price is not None else "",
            "available": bool(o.available) if pinfo.is_set else True,
        })
    cats = [{"name": c.name, "url": f"{reverse('catalog:list')}?category={c.slug}"} for c in search.categories_matching(q)[:3]]
    return JsonResponse({"q": q, "products": out, "categories": cats, "spelling": spelling,
                         "pin": pinfo.code if pinfo.is_set else ""})
