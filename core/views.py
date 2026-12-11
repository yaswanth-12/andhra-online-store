from django.shortcuts import render

from catalog.models import Category, Product
from content.models import Banner
from catalog.services import offers_for_products
from locations.session import current_pin


def home(request):
    pinfo = current_pin(request)
    featured = list(
        Product.objects.visible().filter(is_featured=True)
        .select_related("category").prefetch_related("variants", "images")[:8]
    )
    return render(request, "core/home.html", {
        "categories": Category.objects.all(),
        "featured": featured,
        "offers": offers_for_products(featured, pinfo),
        "banners": Banner.objects.live()[:3],
    })


def privacy(request):
    return render(request, "core/privacy.html")


def terms(request):
    return render(request, "core/terms.html")
