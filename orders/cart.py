from django.db import transaction

from .models import Cart, CartItem

MAX_QTY_PER_LINE = 20


def get_cart(request, create=False):
    if hasattr(request, "_cart") and (request._cart or not create):
        return request._cart
    cart = None
    if request.user.is_authenticated:
        cart = Cart.objects.filter(user=request.user).first()
        if cart is None and create:
            cart = Cart.objects.create(user=request.user)
    else:
        cart_id = request.session.get("cart_id")
        if cart_id:
            cart = Cart.objects.filter(pk=cart_id, user__isnull=True).first()
        if cart is None and create:
            if not request.session.session_key:
                request.session.save()
            cart = Cart.objects.create(session_key=request.session.session_key)
            request.session["cart_id"] = cart.pk
    request._cart = cart
    return cart


def cart_count(request):
    cart = get_cart(request)
    if not cart:
        return 0
    return sum(cart.items.values_list("quantity", flat=True))


def cart_lines(request):
    """{variant_id: {"qty": n, "item_id": id}} for the current cart, so product cards can show a stepper."""
    cart = get_cart(request)
    if not cart:
        return {}
    return {v: {"qty": q, "item_id": i} for i, v, q in cart.items.values_list("id", "variant_id", "quantity")}


@transaction.atomic
def merge_session_cart(cart_id, user):
    """Move a guest cart into the customer's cart when they sign in."""
    if not cart_id:
        return
    guest = Cart.objects.filter(pk=cart_id, user__isnull=True).first()
    if not guest:
        return
    mine, _ = Cart.objects.get_or_create(user=user)
    for item in guest.items.all():
        existing = CartItem.objects.filter(cart=mine, variant=item.variant).first()
        if existing:
            existing.quantity = min(existing.quantity + item.quantity, MAX_QTY_PER_LINE)
            existing.save(update_fields=["quantity"])
        else:
            item.cart = mine
            item.save(update_fields=["cart"])
    if guest.coupon_id and not mine.coupon_id:
        mine.coupon_id = guest.coupon_id
        mine.save(update_fields=["coupon"])
    guest.delete()
