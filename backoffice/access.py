from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def staff_perm(*perms):
    """Signed-in staff with at least one of the given permissions."""

    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not request.user.is_active or not request.user.is_staff:
                raise PermissionDenied
            if perms and not any(request.user.has_perm(p) for p in perms):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return deco


def is_delivery_only(user):
    return user.has_perm("orders.deliver_orders") and not user.has_perm("orders.view_order")
