from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import CONSENT_TEXT, NotifyForm, PinForm
from .models import NotifySignup
from .session import set_pin


def _back(request, fallback="/"):
    nxt = request.POST.get("next") or request.META.get("HTTP_REFERER") or fallback
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = fallback
    return nxt


@require_POST
def set_pincode(request):
    form = PinForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter a valid 6-digit PIN code.")
        return redirect(_back(request))
    info = set_pin(request, form.cleaned_data["pincode"])
    if info.is_active:
        messages.success(request, f"Showing prices and delivery for {info.code} ({info.area_label}).")
    else:
        messages.warning(request, f"We do not deliver to {info.code} yet. You can browse, and we can email you when delivery starts.")
    return redirect(_back(request))


@require_POST
def dismiss_pin_prompt(request):
    request.session["pin_prompt_dismissed"] = True
    return redirect(_back(request))


@require_POST
def notify_signup(request):
    form = NotifyForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter a valid email and tick the consent box.")
        return redirect(_back(request))
    data = form.cleaned_data
    existing = NotifySignup.objects.filter(email__iexact=data["email"], pincode=data["pincode"]).first()
    if existing:
        if existing.unsubscribed_at:
            existing.unsubscribed_at = None
            existing.consent = True
            existing.consent_text = CONSENT_TEXT
            existing.phone = data.get("phone") or existing.phone
            existing.save()
            messages.success(request, f"You are subscribed again. We will email you when delivery starts in {data['pincode']}.")
        else:
            messages.info(request, f"You are already on the list for {data['pincode']}. We will email you when delivery starts.")
        return redirect(_back(request))
    signup = form.save(commit=False)
    signup.email = signup.email.lower()
    signup.consent_text = CONSENT_TEXT
    signup.save()
    return render(request, "locations/notify_done.html", {"signup": signup})


def unsubscribe(request, token):
    signup = get_object_or_404(NotifySignup, unsubscribe_token=token)
    if request.method == "POST":
        if not signup.unsubscribed_at:
            signup.unsubscribed_at = timezone.now()
            signup.save(update_fields=["unsubscribed_at"])
        return render(request, "locations/unsubscribe.html", {"signup": signup, "done": True})
    return render(request, "locations/unsubscribe.html", {"signup": signup, "done": bool(signup.unsubscribed_at)})
