from catalog.models import Category
from locations.session import current_pin
from orders.cart import cart_count

from .models import SiteSettings


def store(request):
    pinfo = current_pin(request)
    return {
        "site": SiteSettings.get(),
        "pinfo": pinfo,
        "cart_count": cart_count(request),
        "nav_categories": Category.objects.all(),
        "show_pin_prompt": not pinfo.is_set and not request.session.get("pin_prompt_dismissed"),
    }
