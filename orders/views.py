import json
from functools import wraps
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from accounts.models import ADDRESS_LIMIT_MESSAGE, MAX_ADDRESSES, Address, add_address
from catalog.models import Variant
from catalog.services import offers_for_variants, pin_info
from core.models import SiteSettings
from core.utils import safe_next
from locations.models import DeliverySlot
from locations.session import current_pin

from . import availability, payments, services
from .cart import MAX_QTY_PER_LINE, cart_count, get_cart
from .forms import CheckoutForm, CustomerRequestForm
from .models import CartItem, Coupon, CustomerRequest, Order, OrderStatus, PaymentAttempt, PaymentStatus
from .pricing import compute_cart

log = logging.getLogger(__name__)


# ------------------------------------------------------------------ cart


def cart_view(request):
    pinfo = current_pin(request)
    cart = get_cart(request)
    totals = compute_cart(cart, pinfo, user=request.user)
    for line in totals.lines:
        # The + button stops at whichever comes first: the per-line limit or the stock we hold.
        stock = getattr(line.offer, "stock", None) if line.offer else None
        line.max_qty = max(1, min(MAX_QTY_PER_LINE, stock)) if stock else MAX_QTY_PER_LINE
    free_progress = None
    threshold = getattr(getattr(pinfo, "pin", None), "free_delivery_threshold", None)
    if totals.lines and threshold and getattr(pinfo.pin, "delivery_charge", 0):
        spent = totals.subtotal - totals.discount_total
        free_progress = {
            "threshold": threshold,
            "gap": max(threshold - spent, 0),
            "percent": max(0, min(100, int(spent * 100 / threshold))),
        }
    issues = availability.issues_for(totals)
    by_item = {i.item_id: i for i in issues}
    for line in totals.lines:
        line.issue = by_item.get(line.item_id)
    return render(request, "orders/cart.html", {
        "cart": cart, "totals": totals, "max_qty": MAX_QTY_PER_LINE, "free_progress": free_progress,
        "issues": issues, "stock_issue_count": len(availability.stock_issues(issues)),
    })


@require_POST
def cart_fix(request):
    """'Update my cart': remove what cannot be bought and reduce the rest to what is left."""
    cart = get_cart(request)
    if cart:
        totals = compute_cart(cart, current_pin(request), user=request.user)
        notes = availability.fix_cart(cart, availability.issues_for(totals))
        for n in notes:
            messages.info(request, n)
        if not notes:
            messages.info(request, "Everything in your cart is available.")
    return redirect(safe_next(request, "orders:cart"))


def _qty(value, default=1):
    try:
        return max(1, min(int(value), MAX_QTY_PER_LINE))
    except (TypeError, ValueError):
        return default


def _wants_json(request):
    return request.headers.get("X-Requested-With") == "fetch" or "application/json" in request.headers.get("Accept", "")


def _line_max(offer):
    stock = getattr(offer, "stock", 0) or 0
    return max(1, min(MAX_QTY_PER_LINE, stock)) if stock else MAX_QTY_PER_LINE


def _widget_json(request, variant, item, offer=None, message="", ok=True, status=200):
    """What the page needs to redraw one Add / − qty + control without reloading."""
    if offer is None:
        offer = offers_for_variants([variant], current_pin(request), for_user=request.user)[variant.id]
    mode = "detail" if request.POST.get("widget", request.GET.get("widget")) == "detail" else "card"
    ctx = {
        "variant_id": variant.id, "line": {"qty": item.quantity, "item_id": item.id} if item else None,
        "max_qty": _line_max(offer), "mode": mode, "next_url": safe_next(request, variant.product.get_absolute_url()),
        "product_name": variant.product.name,
    }
    return JsonResponse({
        "ok": ok, "message": message, "variant": variant.id, "quantity": item.quantity if item else 0,
        "cart_count": cart_count(request), "html": render_to_string("partials/cart_widget.html", ctx, request),
    }, status=status)


@require_POST
def cart_add(request):
    """Server-side gate: nothing gets into the cart unless deliverable to the current PIN (C4 5, 6)."""
    pinfo = current_pin(request)
    variant = get_object_or_404(Variant.objects.select_related("product"), pk=request.POST.get("variant"))
    back = safe_next(request, variant.product.get_absolute_url())
    qty = _qty(request.POST.get("quantity"))
    offer = offers_for_variants([variant], pinfo, for_user=request.user)[variant.id]
    ajax = _wants_json(request) and not request.POST.get("buy_now")
    if not offer.available:
        msg = offer.reason or "This product cannot be delivered to your PIN code."
        if ajax:
            return JsonResponse({"ok": False, "message": msg, "cart_count": cart_count(request)}, status=400)
        messages.error(request, msg)
        return redirect(back)
    cart = get_cart(request, create=True)
    item = CartItem.objects.filter(cart=cart, variant=variant).first()
    new_qty = min((item.quantity if item else 0) + qty, MAX_QTY_PER_LINE, offer.stock)
    if new_qty < 1:
        if ajax:
            return JsonResponse({"ok": False, "message": "This product is out of stock.", "cart_count": cart_count(request)}, status=400)
        messages.error(request, "This product is out of stock.")
        return redirect(back)
    if item:
        item.quantity = new_qty
        item.save(update_fields=["quantity"])
    else:
        item = CartItem.objects.create(cart=cart, variant=variant, quantity=new_qty)
    if request.POST.get("buy_now"):
        return redirect("orders:checkout")
    msg = f"Added {variant.product.name} ({variant.label}) to your cart."
    if ajax:
        return _widget_json(request, variant, item, offer, message=msg)
    messages.success(request, msg)
    return redirect(back)


@require_POST
def cart_update(request, item_id):
    cart = get_cart(request)
    item = get_object_or_404(CartItem.objects.select_related("variant__product"), pk=item_id, cart=cart) if cart else None
    if item is None:
        raise Http404
    offer = offers_for_variants([item.variant], current_pin(request), for_user=request.user)[item.variant_id]
    item.quantity = min(_qty(request.POST.get("quantity"), item.quantity), _line_max(offer))
    item.save(update_fields=["quantity"])
    if _wants_json(request):
        return _widget_json(request, item.variant, item, offer)
    return redirect(safe_next(request, reverse("orders:cart")))


@require_POST
def cart_remove(request, item_id):
    cart = get_cart(request)
    item = CartItem.objects.select_related("variant__product").filter(pk=item_id, cart=cart).first() if cart else None
    variant = item.variant if item else None
    if item:
        item.delete()
    if _wants_json(request):
        if variant is None:
            return JsonResponse({"ok": False, "message": "That item is no longer in your cart.", "cart_count": cart_count(request)}, status=404)
        return _widget_json(request, variant, None, message="Removed from your cart.")
    messages.info(request, "Item removed from your cart.")
    return redirect(safe_next(request, reverse("orders:cart")))


def cart_widget(request):
    """The control for one pack size (used when the customer switches pack size on a product page)."""
    variant = get_object_or_404(Variant.objects.select_related("product"), pk=request.GET.get("variant"))
    cart = get_cart(request)
    item = CartItem.objects.filter(cart=cart, variant=variant).first() if cart else None
    return _widget_json(request, variant, item)


@require_POST
def cart_coupon(request):
    cart = get_cart(request, create=True)
    if request.POST.get("remove"):
        cart.coupon = None
        cart.save(update_fields=["coupon"])
        messages.info(request, "Coupon removed.")
        return redirect("orders:cart")
    code = request.POST.get("code", "").strip().upper()
    coupon = Coupon.objects.filter(code=code).first()
    if not coupon:
        messages.error(request, "That coupon code is not valid.")
        return redirect("orders:cart")
    cart.coupon = coupon
    cart.save(update_fields=["coupon"])
    totals = compute_cart(cart, current_pin(request), user=request.user)
    if totals.coupon_error:
        cart.coupon = None
        cart.save(update_fields=["coupon"])
        messages.error(request, totals.coupon_error)
    else:
        messages.success(request, f"Coupon {code} applied.")
    return redirect("orders:cart")


# ------------------------------------------------------------------ checkout


def _slots_for(pin):
    if pin is None or not pin.offers_slots:
        return DeliverySlot.objects.none()
    return pin.slots.filter(is_active=True)


def checkout(request):
    """A2 flow: cart re-check, address, PIN mismatch confirmation, serviceability re-check, payment."""
    selected = current_pin(request)
    cart = get_cart(request)
    if not cart or not cart.items.exists():
        messages.info(request, "Your cart is empty.")
        return redirect("orders:cart")
    if not request.user.is_authenticated:
        # Orders need an account. The cart stays in the session (and a browser copy) and joins the
        # account cart when the customer signs in or signs up, then they come straight back here.
        messages.info(request, "Sign in or create an account to place your order. Your cart is saved.")
        return redirect(f"{reverse('accounts:login')}?next={reverse('orders:checkout')}")
    if request.method == "POST" and request.POST.get("checkout_key"):
        # Pay pressed twice, or the form sent again: carry on with the order this key already made.
        existing = Order.objects.filter(checkout_key=request.POST["checkout_key"][:64], user=request.user).first()
        if existing:
            return _resume_order(request, existing)
    if not selected.is_active:
        messages.error(request, "Choose a PIN code where we deliver before checking out.")
        return redirect("orders:cart")
    cart_totals = compute_cart(cart, selected, user=request.user)
    stock_problems = availability.issues_for(cart_totals)
    if stock_problems and request.method != "POST":
        # Opening checkout re-checks the cart; anything that changed is shown on the cart page.
        messages.error(request, "Some items in your cart changed. Please review them before you check out.")
        return redirect("orders:cart")

    s = SiteSettings.get()
    user = request.user if request.user.is_authenticated else None
    initial = {"payment_method": "upi", "state": "Telangana" if (selected.pin and selected.pin.city == "Hyderabad") else "Andhra Pradesh",
               "pincode": selected.code, "city": selected.pin.city if selected.pin else ""}
    if user:
        initial.update({"email": user.email or "", "phone": user.phone or "", "full_name": user.full_name, "ship_phone": user.phone or ""})
        default = next((a for a in user.addresses.all() if a.is_default), None) or user.addresses.first()
        if default:
            initial["saved_address"] = str(default.pk)
        else:
            initial["saved_address"] = "new"

    all_slots = DeliverySlot.objects.filter(is_active=True, pincode__status="active")
    form = CheckoutForm(request.POST or None, user=user, slots=all_slots, initial=initial)
    # One-time key for this checkout page. Pressing Pay twice (or the browser resending the form)
    # sends the same key, and we return the order already made for it instead of making another.
    key = (request.POST.get("checkout_key") or "")[:64] or uuid.uuid4().hex
    ctx = {"form": form, "totals": cart_totals, "slots": _slots_for(selected.pin), "site": s, "selected": selected,
           "checkout_key": key, "address_limit": bool(user and user.addresses.count() >= MAX_ADDRESSES)}

    if request.method == "POST" and stock_problems:
        # Pay was pressed but the cart changed since the page opened: nothing is created, and
        # the customer sees exactly what changed.
        ctx["stock_issues"] = stock_problems
        return render(request, "orders/checkout.html", ctx)
    if request.method != "POST" or not form.is_valid():
        return render(request, "orders/checkout.html", ctx)

    data = form.cleaned_data
    address = data["address"]
    delivery = pin_info(address["pincode"])
    ctx["slots"] = _slots_for(delivery.pin)

    # Address PIN differs from selected PIN: customer must confirm (A3.7).
    if delivery.code != selected.code and not data.get("confirm_pin_mismatch"):
        ctx["pin_mismatch"] = delivery
        return render(request, "orders/checkout.html", ctx)

    # Delivery slot must belong to the delivery PIN when that PIN offers slots.
    slot = data.get("slot")
    if delivery.pin and delivery.pin.offers_slots and ctx["slots"].exists():
        if slot is None or slot.pincode_id != delivery.pin.id:
            form.add_error("slot", "Choose a delivery slot.")
            return render(request, "orders/checkout.html", ctx)
    else:
        slot = None

    # Serviceability re-check before payment (A3.7, C4 10). Prices follow the delivery PIN.
    totals = compute_cart(cart, delivery, express=data.get("express"), user=request.user, email=data["email"])
    ctx["totals"] = totals
    try:
        if cart.coupon and totals.coupon_error:
            raise services.CheckoutBlocked(f"Coupon {cart.coupon.code}: {totals.coupon_error}")
        order = services.create_order(
            totals=totals, pinfo=delivery, contact={"email": data["email"], "phone": data["phone"]}, address=address,
            user=user, selected_pincode=selected.code, mismatch_confirmed=delivery.code != selected.code,
            slot=slot, express=data.get("express"), notes=data.get("notes", ""), payment_method=data["payment_method"],
            cart=cart, checkout_key=request.POST.get("checkout_key") or None,
        )
    except services.CheckoutBlocked as e:
        # Someone else may have taken the last units a moment ago: show what is left now.
        fresh = availability.issues_for(compute_cart(cart, delivery, user=request.user)) if delivery.is_active else []
        if fresh:
            ctx["stock_issues"] = fresh
        else:
            ctx["blocked"] = str(e)
        return render(request, "orders/checkout.html", ctx)
    except IntegrityError:
        # The same key arrived twice at the same moment: the other request made the order.
        existing = Order.objects.filter(checkout_key=request.POST.get("checkout_key"), user=request.user).first()
        if existing:
            return _resume_order(request, existing)
        raise

    if user and data.get("save_address") and (data.get("saved_address") or "new") == "new":
        if add_address(user, **address) is None:
            messages.info(request, ADDRESS_LIMIT_MESSAGE.replace("to add another.", "to save new ones.") + " Your order was placed with this address.")
    if user:
        _save_contact(user, data)
    if user and not user.full_name and address.get("full_name"):
        user.full_name = address["full_name"]
        user.save(update_fields=["full_name"])
    request.session["last_order"] = order.number
    return _go_to_gateway(request, order)


def _save_contact(user, data):
    """Keep what the customer typed at checkout on their account when the account lacked it
    (and nobody else already uses it), so they are not asked again next time."""
    from accounts.models import User

    fields = []
    if not user.phone and data.get("phone") and not User.objects.filter(phone=data["phone"]).exclude(pk=user.pk).exists():
        user.phone = data["phone"]
        fields.append("phone")
    if not user.email and data.get("email") and not User.objects.filter(email__iexact=data["email"]).exclude(pk=user.pk).exists():
        user.email = data["email"]
        fields.append("email")
    if fields:
        user.save(update_fields=fields)


def _resume_order(request, order):
    """A repeat of a checkout that already made this order: carry on with it, never make another."""
    request.session["last_order"] = order.number
    if order.is_payment_open and not order.is_payment_expired:
        return _go_to_gateway(request, order)
    return redirect(order.get_absolute_url())


def _go_to_gateway(request, order):
    try:
        _, url = payments.start_payment(order)
    except Exception:
        log.exception("Could not start payment for %s", order.number)
        messages.error(request, "We could not reach the payment gateway. Your order is saved. Please try paying again.")
        return redirect(order.get_absolute_url())
    return redirect(url)


# ------------------------------------------------------------------ order pages


class _SignInNeeded(Exception):
    pass


def _can_view_order(request, order):
    """An order belongs to the account that placed it. Knowing its number (or even its link) is not
    enough: the signed-in owner, or staff who may view orders, can open it. Only old guest orders
    (placed before accounts were required) are still reachable by their private link alone."""
    if order.user_id is None:
        return True
    u = request.user
    if not u.is_authenticated:
        raise _SignInNeeded
    return u.pk == order.user_id or (u.is_staff and u.has_perm("orders.view_order"))


def _order_view(view):
    """Sends a signed-out visitor to sign in first; anyone else's order looks like a missing page."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except _SignInNeeded:
            if _wants_json(request) or request.method != "GET":
                return HttpResponse(status=401)
            return redirect_to_login(request.get_full_path())
    return wrapper


def _get_order(request, number, token):
    order = get_object_or_404(Order.objects.select_related("pincode", "user"), number=number, public_token=token)
    if not _can_view_order(request, order):
        raise Http404
    if order.is_payment_open and order.is_payment_expired and order.payment_status != PaymentStatus.EXPIRED:
        services.expire_stale_orders()
        order.refresh_from_db()
    return order


def _clear_cart_after_payment(request, order):
    """Empty the cart once the order is paid. Failed, cancelled and expired payments never reach here.

    The webhook already does this when it confirms the payment; this repeats it for the owner who
    lands on the order page, which covers a session that changed on the way and a cart that was
    refilled from the browser copy. Only lines added before the order was placed are removed.
    """
    if order.payment_status != PaymentStatus.PAID:
        return
    owner = request.user.is_authenticated and order.user_id == request.user.id
    if owner or request.session.get("last_order") == order.number:
        services._empty_paid_cart(order)
    if request.session.get("last_order") == order.number:
        request.session.pop("last_order", None)


@_order_view
def order_detail(request, number, token):
    order = _get_order(request, number, token)
    stock_issues = availability.from_session(request.session.pop("stock_issues", None))
    _clear_cart_after_payment(request, order)
    s = SiteSettings.get()
    now = timezone.now()
    can_cancel = (
        order.status in (OrderStatus.PAID, OrderStatus.CONFIRMED, OrderStatus.PACKED)
        and order.paid_at and now <= order.paid_at + timedelta(hours=s.cancellation_window_hours)
    )
    can_return = (
        order.status == OrderStatus.DELIVERED and order.delivered_at
        and now <= order.delivered_at + timedelta(days=s.return_window_days)
    )
    open_requests = {r.kind for r in order.requests.all() if r.status == CustomerRequest.OPEN}
    return render(request, "orders/detail.html", {
        "order": order,
        "items": order.items.all(),
        "history": order.history.all(),
        "requests": order.requests.all(),
        "can_cancel": can_cancel and "cancel" not in open_requests,
        "can_return": can_return and "return" not in open_requests,
        "request_form": CustomerRequestForm(),
        "is_mock": settings.PAYMENT_GATEWAY == "mock",
        "stock_issues": stock_issues,
    })


@_order_view
def order_status_json(request, number, token):
    order = _get_order(request, number, token)
    return JsonResponse({"status": order.status, "payment_status": order.payment_status, "status_label": order.get_status_display()})


@require_POST
@_order_view
def order_pay(request, number, token):
    """Retry payment for a pending, failed, or expired order (A4 retry loop)."""
    order = _get_order(request, number, token)
    if not order.is_payment_open:
        messages.info(request, "This order does not need payment.")
        return redirect(order.get_absolute_url())
    try:
        order = services.renew_payment_window(order)
    except services.CheckoutBlocked as e:
        found = availability.order_issues(order)
        if found:
            request.session["stock_issues"] = availability.to_session(found)
        else:
            messages.error(request, f"Payment blocked: {e}")
        return redirect(order.get_absolute_url())
    request.session["last_order"] = order.number
    return _go_to_gateway(request, order)


@_order_view
def invoice(request, number, token):
    order = _get_order(request, number, token)
    if order.payment_status not in (PaymentStatus.PAID, PaymentStatus.REFUNDED, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUND_PENDING) or not order.invoice_number:
        raise Http404("Invoice is available once payment is confirmed.")
    s = SiteSettings.get()
    inter_state = order.ship_state.strip().lower() != s.store_state.strip().lower()
    return render(request, "orders/invoice.html", {"order": order, "items": order.items.all(), "inter_state": inter_state})


@require_POST
@_order_view
def order_request(request, number, token):
    order = _get_order(request, number, token)
    form = CustomerRequestForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please tell us the reason.")
        return redirect(order.get_absolute_url())
    kind = form.cleaned_data["kind"]
    s = SiteSettings.get()
    now = timezone.now()
    if kind == CustomerRequest.CANCEL:
        ok = order.status in (OrderStatus.PAID, OrderStatus.CONFIRMED, OrderStatus.PACKED) and order.paid_at and now <= order.paid_at + timedelta(hours=s.cancellation_window_hours)
    else:
        ok = order.status == OrderStatus.DELIVERED and order.delivered_at and now <= order.delivered_at + timedelta(days=s.return_window_days)
    if not ok:
        messages.error(request, "This order is outside the window for that request. Please contact support.")
        return redirect(order.get_absolute_url())
    if order.requests.filter(kind=kind, status=CustomerRequest.OPEN).exists():
        messages.info(request, "We already have your request and will get back to you soon.")
        return redirect(order.get_absolute_url())
    CustomerRequest.objects.create(order=order, kind=kind, reason=form.cleaned_data["reason"])
    services.flag_for_review(order, f"Customer requested {'cancellation' if kind == 'cancel' else 'a return'}.", actor="customer")
    messages.success(request, "Your request has been sent. We will email you once it is reviewed.")
    return redirect(order.get_absolute_url())


@require_POST
@_order_view
def reorder(request, number, token):
    """Add a past order's items to the cart, subject to current PIN availability (A3.9)."""
    order = _get_order(request, number, token)
    pinfo = current_pin(request)
    items = [i for i in order.items.select_related("variant__product") if i.variant]
    offers = offers_for_variants([i.variant for i in items], pinfo)
    cart = get_cart(request, create=True)
    added, skipped = [], []
    with transaction.atomic():
        for i in items:
            o = offers[i.variant_id]
            if not o.available:
                skipped.append(f"{i.product_name} ({i.variant_label})")
                continue
            item, _ = CartItem.objects.get_or_create(cart=cart, variant=i.variant, defaults={"quantity": 0})
            item.quantity = min(item.quantity + i.quantity, MAX_QTY_PER_LINE, o.stock)
            item.save(update_fields=["quantity"])
            added.append(i.product_name)
    if added:
        messages.success(request, f"Added {len(added)} item(s) to your cart.")
    if skipped:
        messages.warning(request, "Not available for your PIN code right now: " + ", ".join(skipped))
    return redirect("orders:cart")


# ------------------------------------------------------------------ gateways


def _own_payment_page(request, order):
    """The gateway pages are for whoever is paying: the signed-in owner, or the browser that just placed the order."""
    if order.user_id is None:
        return request.session.get("last_order") == order.number
    return request.user.is_authenticated and request.user.pk == order.user_id


def mock_gateway(request, gateway_order_id):
    """Simulated gateway page for development. Sends a signed server-side webhook."""
    if settings.PAYMENT_GATEWAY != "mock":
        raise Http404
    attempt = get_object_or_404(PaymentAttempt.objects.select_related("order"), gateway_order_id=gateway_order_id, gateway="mock")
    order = attempt.order
    if not _own_payment_page(request, order):
        raise Http404
    if request.method == "POST":
        outcome = request.POST.get("outcome")
        if outcome not in ("success", "fail", "cancel", "tampered", "nowebhook"):
            return HttpResponseBadRequest()
        if outcome != "nowebhook":
            amount = attempt.amount_paise + 100 if outcome == "tampered" else None
            body = payments.build_mock_event(attempt, "success" if outcome == "tampered" else outcome, amount_paise=amount)
            payments.process_event(
                gateway_name="mock", body=body, signature=payments.sign(body, settings.MOCK_WEBHOOK_SECRET),
                event_id=f"evt_{attempt.gateway_order_id}_{outcome}_{timezone.now().timestamp()}", secret=settings.MOCK_WEBHOOK_SECRET,
            )
        return redirect(order.get_absolute_url() + "?from=gateway")
    return render(request, "orders/mock_gateway.html", {"attempt": attempt, "order": order, "amount": attempt.amount_paise / 100})


def razorpay_checkout(request, gateway_order_id):
    attempt = get_object_or_404(PaymentAttempt.objects.select_related("order"), gateway_order_id=gateway_order_id, gateway="razorpay")
    if not _own_payment_page(request, attempt.order):
        raise Http404
    return render(request, "orders/razorpay_checkout.html", {
        "attempt": attempt, "order": attempt.order, "key_id": settings.RAZORPAY_KEY_ID,
        "return_url": reverse("orders:razorpay_return"),
    })


@require_POST
def razorpay_return(request):
    """Browser redirect after Razorpay Checkout. Informational only: never confirms the order."""
    attempt = get_object_or_404(PaymentAttempt.objects.select_related("order"), gateway_order_id=request.POST.get("razorpay_order_id", ""), gateway="razorpay")
    if not _own_payment_page(request, attempt.order):
        raise Http404
    return redirect(attempt.order.get_absolute_url() + "?from=gateway")


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    result = payments.process_event(
        gateway_name="razorpay", body=request.body, signature=request.headers.get("X-Razorpay-Signature", ""),
        event_id=request.headers.get("X-Razorpay-Event-Id", ""), secret=settings.RAZORPAY_WEBHOOK_SECRET,
    )
    if result.startswith("invalid signature"):
        return HttpResponse(status=400)
    return JsonResponse({"result": result})


@csrf_exempt
@require_POST
def mock_webhook(request):
    if settings.PAYMENT_GATEWAY != "mock":
        raise Http404
    result = payments.process_event(
        gateway_name="mock", body=request.body, signature=request.headers.get("X-Mock-Signature", ""),
        event_id=request.headers.get("X-Mock-Event-Id", ""), secret=settings.MOCK_WEBHOOK_SECRET,
    )
    if result.startswith("invalid signature"):
        return HttpResponse(status=400)
    return JsonResponse({"result": result})
