from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.shortcuts import render


def staff_perm(*perms):
    """Signed-in staff with at least one of the given permissions."""

    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not request.user.is_active or not request.user.is_staff:
                return forbidden(request)
            if perms and not any(request.user.has_perm(p) for p in perms):
                return forbidden(request)
            return view(request, *args, **kwargs)

        return wrapper

    return deco


def forbidden(request):
    """A friendly 403 page (no exception, so no traceback in the server log).
    Customers are offered to sign out and sign in with a staff account."""
    return render(request, "403.html", {"denied_path": request.get_full_path()}, status=403)


def is_delivery_only(user):
    return user.has_perm("orders.deliver_orders") and not user.has_perm("orders.view_order")
