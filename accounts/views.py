from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.mail import send_mail
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog.services import offers_for_products
from core.models import SiteSettings
from core.utils import safe_next
from locations.session import current_pin

from .forms import AddressForm, ContactChangeForm, IdentifierForm, OTPForm, PasswordLoginForm, ProfileForm, RegisterForm
from .models import ADDRESS_LIMIT_MESSAGE, MAX_ADDRESSES, Address, OTPCode, User, add_address
from .sms import send_sms

MAX_PASSWORD_FAILS = 10  # wrong passwords per account name, or per address, in 15 minutes
OTP_SESSION = "otp_login"
MAX_OTP_PER_15_MIN = 5


def _send_otp(request, identifier, purpose, extra=None):
    channel = OTPCode.EMAIL if "@" in identifier else OTPCode.PHONE
    if OTPCode.recent_count(identifier) >= MAX_OTP_PER_15_MIN:
        messages.error(request, "Too many codes requested. Please wait 15 minutes and try again.")
        return False
    _, code = OTPCode.issue(channel, identifier)
    store = SiteSettings.get().store_name
    text = f"{code} is your {store} sign-in code. It expires in {OTPCode.TTL_MINUTES} minutes. Do not share it."
    if channel == OTPCode.EMAIL:
        send_mail(f"Your {store} sign-in code", text, settings.DEFAULT_FROM_EMAIL, [identifier])
    else:
        send_sms(identifier, text)
    request.session[OTP_SESSION] = {
        "target": identifier, "channel": channel, "purpose": purpose,
        "next": safe_next(request, ""), "extra": extra or {},
    }
    return True


def login_view(request):
    if request.user.is_authenticated:
        return redirect(safe_next(request, "accounts:dashboard"))
    otp_form = IdentifierForm(prefix="otp")
    pw_form = PasswordLoginForm(prefix="pw")
    mode = request.GET.get("mode", "otp")
    if request.method == "POST":
        mode = request.POST.get("mode", "otp")
        if mode == "otp":
            otp_form = IdentifierForm(request.POST, prefix="otp")
            if otp_form.is_valid():
                ident = otp_form.cleaned_data["identifier"]
                exists = User.objects.filter(email__iexact=ident).exists() if "@" in ident else User.objects.filter(phone=ident).exists()
                if not exists:
                    otp_form.add_error("identifier", "We could not find an account with that. Check it, or create an account below.")
                elif _send_otp(request, ident, "login"):
                    return redirect("accounts:verify")
        else:
            pw_form = PasswordLoginForm(request.POST, prefix="pw")
            if pw_form.is_valid():
                ident = pw_form.cleaned_data["identifier"].strip().lower()
                keys = [f"pwfail:id:{ident}", f"pwfail:ip:{request.META.get('REMOTE_ADDR', '')}"]
                if any(cache.get(k, 0) >= MAX_PASSWORD_FAILS for k in keys):
                    pw_form.add_error(None, "Too many sign-in attempts. Please wait 15 minutes, or sign in with a code instead.")
                else:
                    user = authenticate(request, username=pw_form.cleaned_data["identifier"], password=pw_form.cleaned_data["password"])
                    if user:
                        for k in keys[:1]:
                            cache.delete(k)
                        login(request, user, backend="accounts.backends.EmailOrPhoneBackend")
                        return redirect(safe_next(request, "accounts:dashboard"))
                    for k in keys:
                        cache.add(k, 0, 15 * 60)
                        try:
                            cache.incr(k)
                        except ValueError:
                            cache.set(k, 1, 15 * 60)
                    pw_form.add_error(None, "That email or mobile number and password do not match.")
    return render(request, "accounts/login.html", {"otp_form": otp_form, "pw_form": pw_form, "mode": mode, "next": safe_next(request, "")})


def register_view(request):
    if request.user.is_authenticated:
        return redirect(safe_next(request, "accounts:dashboard"))
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        from django.contrib.auth.hashers import make_password

        d = form.cleaned_data
        extra = {"full_name": d["full_name"], "email": d["email"], "phone": d["phone"],
                 "password_hash": make_password(d["password"])}
        if _send_otp(request, d["identifier"], "register", extra):
            where = "email" if d["email"] else "mobile number"
            messages.info(request, f"We sent a code to your {where} {d['identifier']} to confirm it.")
            return redirect("accounts:verify")
    return render(request, "accounts/register.html", {"form": form, "next": safe_next(request, "")})


def verify_view(request):
    pending = request.session.get(OTP_SESSION)
    if not pending:
        return redirect("accounts:login")
    form = OTPForm(request.POST or None)
    if request.method == "POST" and request.POST.get("resend"):
        _send_otp(request, pending["target"], pending["purpose"], pending.get("extra"))
        messages.info(request, "We sent a new code.")
        return redirect("accounts:verify")
    if request.method == "POST" and form.is_valid():
        otp = OTPCode.objects.filter(target=pending["target"], used_at__isnull=True).first()
        if otp and otp.verify(form.cleaned_data["code"]):
            if pending["purpose"] == "change_contact":
                return _apply_contact_change(request, pending)
            user = _user_for(pending)
            if user is None:
                messages.error(request, "This account is disabled.")
                return redirect("accounts:login")
            login(request, user, backend="accounts.backends.EmailOrPhoneBackend")
            request.session.pop(OTP_SESSION, None)
            if not user.full_name:
                messages.info(request, "Welcome! Add your name to finish setting up your account.")
                return redirect("accounts:profile")
            return redirect(pending.get("next") or "accounts:dashboard")
        form.add_error("code", "That code is wrong or has expired.")
    return render(request, "accounts/verify.html", {"form": form, "target": pending["target"], "channel": pending["channel"],
                                                       "changing": pending["purpose"] == "change_contact"})


def _user_for(pending):
    target = pending["target"]
    if pending["purpose"] == "register":
        x = pending["extra"]
        existing = (User.objects.filter(email__iexact=x["email"]).first() if x.get("email")
                    else User.objects.filter(phone=x.get("phone")).first())
        if existing:
            user = existing
        else:
            user = User.objects.create_user(email=x.get("email"), phone=x.get("phone"), full_name=x["full_name"])
            if x.get("password_hash"):
                user.password = x["password_hash"]
                user.save(update_fields=["password"])
        return user if user.is_active else None
    if pending["channel"] == OTPCode.EMAIL:
        user = User.objects.filter(email__iexact=target).first()
    else:
        user = User.objects.filter(phone=target).first()
    return user if user and user.is_active else None


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You are signed out.")
    return redirect(safe_next(request, "core:home"))


@login_required
def dashboard(request):
    orders = request.user.orders.select_related("pincode").prefetch_related("items")
    return render(request, "accounts/dashboard.html", {"orders": orders})


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        if form.cleaned_data.get("preferred_pincode"):
            from locations.session import set_pin

            set_pin(request, form.cleaned_data["preferred_pincode"])
        messages.success(request, "Profile saved.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


@login_required
def contact_change(request, kind):
    """Step 1 of changing the email or mobile number: ask for the new one and send a code to it.
    Nothing changes on the account until that code is entered (verify_view)."""
    if kind not in ("email", "phone"):
        raise Http404
    user = request.user
    form = ContactChangeForm(request.POST or None, kind=kind, user=user)
    if request.method == "POST" and form.is_valid():
        value = form.cleaned_data["value"]
        if _send_otp(request, value, "change_contact", {"field": kind, "value": value, "user_id": user.pk}):
            messages.info(request, f"We sent a code to {value}. Enter it to confirm the change.")
            return redirect("accounts:verify")
    current = user.email if kind == "email" else user.phone
    return render(request, "accounts/contact_change.html", {"form": form, "kind": kind, "current": current})


def _apply_contact_change(request, pending):
    """The code for a new email or mobile number was right: move the account to it, then release the old one."""
    from django.db import IntegrityError

    x = pending["extra"]
    request.session.pop(OTP_SESSION, None)
    user = request.user
    if not user.is_authenticated or user.pk != x.get("user_id"):
        messages.error(request, "Please sign in to your account and try again.")
        return redirect("accounts:login")
    field, value = x["field"], x["value"]
    if field == "email":
        taken = User.objects.filter(email__iexact=value).exclude(pk=user.pk).exists()
    else:
        taken = User.objects.filter(phone=value).exclude(pk=user.pk).exists()
    try:
        if taken:
            raise IntegrityError
        setattr(user, field, value)
        user.save(update_fields=[field])
    except IntegrityError:
        messages.error(request, "That belongs to another account now, so we could not use it.")
        return redirect("accounts:profile")
    messages.success(request, ("Your email" if field == "email" else "Your mobile number") + f" is now {value}. "
                     "Your orders and saved details stay with your account.")
    return redirect("accounts:profile")


@login_required
def addresses(request):
    rows = list(request.user.addresses.all())
    return render(request, "accounts/addresses.html", {
        "addresses": rows, "at_limit": len(rows) >= MAX_ADDRESSES, "max_addresses": MAX_ADDRESSES,
        "remaining": max(MAX_ADDRESSES - len(rows), 0), "slots": range(1, MAX_ADDRESSES + 1),
    })


@login_required
def address_edit(request, pk=None):
    instance = get_object_or_404(Address, pk=pk, user=request.user) if pk else None
    initial = {} if instance else {"full_name": request.user.full_name, "phone": request.user.phone, "pincode": current_pin(request).code}
    if instance is None and request.user.addresses.count() >= MAX_ADDRESSES:
        messages.error(request, ADDRESS_LIMIT_MESSAGE)
        return redirect("accounts:addresses")
    form = AddressForm(request.POST or None, instance=instance, initial=initial)
    if request.method == "POST" and form.is_valid():
        if instance is None:
            fields = {k: v for k, v in form.cleaned_data.items() if k != "is_default"}
            if add_address(request.user, is_default=bool(form.cleaned_data.get("is_default")) or None, **fields) is None:
                messages.error(request, ADDRESS_LIMIT_MESSAGE)
                return redirect("accounts:addresses")
        else:
            form.save()
        messages.success(request, "Address saved.")
        return redirect(safe_next(request, "accounts:addresses"))
    return render(request, "accounts/address_form.html", {"form": form, "instance": instance})


@login_required
@require_POST
def address_delete(request, pk):
    addr = get_object_or_404(Address, pk=pk, user=request.user)
    was_default = addr.is_default
    addr.delete()
    if was_default:
        nxt = request.user.addresses.first()
        if nxt:
            nxt.is_default = True
            nxt.save()
    messages.info(request, "Address deleted.")
    return redirect("accounts:addresses")


@login_required
def favourites(request):
    products = [f.product for f in request.user.favourites.select_related("product__category").prefetch_related("product__variants", "product__images") if f.product.is_visible and not f.product.is_deleted]
    return render(request, "accounts/favourites.html", {"products": products, "offers": offers_for_products(products, current_pin(request))})
