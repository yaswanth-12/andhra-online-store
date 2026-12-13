from catalog.models import Category
from locations.session import current_pin
from orders.cart import cart_count, cart_lines

from .models import SiteSettings


NO_PIN_PROMPT = ("/account/", "/staff/", "/orders/", "/pay/", "/unsubscribe/", "/privacy/", "/terms/")


def store(request):
    pinfo = current_pin(request)
    return {
        "site": SiteSettings.get(),
        "pinfo": pinfo,
        "cart_count": cart_count(request),
        "cart_lines": cart_lines(request),
        # Lets the browser copy of a signed-out cart tell "emptied on purpose" from "session lost".
        "session_cart_id": request.session.get("cart_id") or 0,
        "nav_categories": Category.objects.all(),
        # Ask for a PIN only on shopping pages, not on sign-in, order, payment or staff pages.
        "show_pin_prompt": not pinfo.is_set and not request.session.get("pin_prompt_dismissed")
        and not request.path.startswith(NO_PIN_PROMPT),
    }


def csp(request):
    """The per-request nonce that lets our own inline scripts run under the Content-Security-Policy."""
    return {"csp_nonce": getattr(request, "csp_nonce", "")}
