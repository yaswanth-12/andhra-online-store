from django.utils.http import url_has_allowed_host_and_scheme


def safe_next(request, fallback="/", value=None):
    nxt = value if value is not None else (request.POST.get("next") or request.GET.get("next") or "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return fallback
