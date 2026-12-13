import secrets

from django.conf import settings

from .audit import set_current_request


class AuditUserMiddleware:
    """Makes the current request available to audit logging."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        set_current_request(request)
        try:
            return self.get_response(request)
        finally:
            set_current_request(None)


# Pages that show personal data must not be kept by the browser or a shared cache (back button after sign-out, etc.).
_PRIVATE_PREFIXES = ("/account/", "/orders/", "/checkout/", "/cart/", "/staff/", "/backoffice/", "/pay/")


class SecurityHeadersMiddleware:
    """Content-Security-Policy with a per-request nonce, Permissions-Policy, and no-store for private pages."""

    def __init__(self, get_response):
        self.get_response = get_response

    def policy(self, nonce):
        razorpay = settings.PAYMENT_GATEWAY == "razorpay"
        script = f"'self' 'nonce-{nonce}'" + (" https://checkout.razorpay.com" if razorpay else "")
        connect = "'self'" + (" https://lumberjack.razorpay.com https://api.razorpay.com" if razorpay else "")
        frame = "'self'" + (" https://api.razorpay.com https://checkout.razorpay.com" if razorpay else "")
        parts = [
            "default-src 'self'",
            f"script-src {script}",
            # Inline style attributes are used throughout the templates and by the map library.
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
            "font-src 'self' https://fonts.gstatic.com data:",
            "img-src 'self' data: blob: https:",
            f"connect-src {connect}",
            f"frame-src {frame}",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
        return "; ".join(parts)

    def __call__(self, request):
        request.csp_nonce = secrets.token_urlsafe(16)
        response = self.get_response(request)
        mode = getattr(settings, "CSP_MODE", "enforce")
        if mode != "off" and "Content-Security-Policy" not in response:
            name = "Content-Security-Policy-Report-Only" if mode == "report-only" else "Content-Security-Policy"
            response[name] = self.policy(request.csp_nonce)
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), usb=(), geolocation=(self)")
        if "Cache-Control" not in response and (
            request.path.startswith(_PRIVATE_PREFIXES) or getattr(request, "user", None) and request.user.is_authenticated
        ):
            response["Cache-Control"] = "private, no-store"
        return response
