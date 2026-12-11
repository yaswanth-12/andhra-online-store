from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from locations.session import SESSION_KEY
from orders.cart import merge_session_cart


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    if request is None:
        return
    merge_session_cart(request.session.pop("cart_id", None), user)
    for attr in ("_cart", "_pinfo"):
        if hasattr(request, attr):
            delattr(request, attr)
    pin = request.session.get(SESSION_KEY)
    if pin and user.preferred_pincode != pin:
        user.preferred_pincode = pin
        user.save(update_fields=["preferred_pincode"])
    elif not pin and user.preferred_pincode:
        request.session[SESSION_KEY] = user.preferred_pincode
