"""The customer's selected PIN code, stored on the session and profile (A3.1, C2)."""
from catalog.services import pin_info

from .models import PinHistory

SESSION_KEY = "pincode"


def current_pin(request):
    if not hasattr(request, "_pinfo"):
        code = request.session.get(SESSION_KEY, "")
        if not code and request.user.is_authenticated and request.user.preferred_pincode:
            code = request.user.preferred_pincode
            request.session[SESSION_KEY] = code
        request._pinfo = pin_info(code)
    return request._pinfo


def set_pin(request, code):
    request.session[SESSION_KEY] = code
    if not request.session.session_key:
        request.session.save()
    if hasattr(request, "_pinfo"):
        del request._pinfo
    info = current_pin(request)
    user = request.user if request.user.is_authenticated else None
    if user and user.preferred_pincode != code:
        user.preferred_pincode = code
        user.save(update_fields=["preferred_pincode"])
    PinHistory.objects.create(
        pincode=code, session_key=request.session.session_key or "", user=user, status_at_time=info.status or ""
    )
    return info
