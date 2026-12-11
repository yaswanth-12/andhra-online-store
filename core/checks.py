from django.conf import settings
from django.core.checks import Warning, register


@register(deploy=True)
def production_settings(app_configs, **kwargs):
    """Remind whoever deploys about placeholders that must not go live (SRS C1, open items)."""
    out = []
    if settings.PAYMENT_GATEWAY == "mock":
        out.append(Warning("PAYMENT_GATEWAY is 'mock': customers cannot really pay.",
                           hint="Set PAYMENT_GATEWAY=razorpay with live keys once FSSAI and GST are in place.", id="store.W001"))
    if settings.PAYMENT_GATEWAY == "razorpay" and not settings.RAZORPAY_WEBHOOK_SECRET:
        out.append(Warning("RAZORPAY_WEBHOOK_SECRET is empty, so no order can be confirmed.", id="store.W002"))
    if "console" in settings.EMAIL_BACKEND:
        out.append(Warning("Emails go to the console, not to customers.", hint="Set the SMTP settings in .env.", id="store.W003"))
    if settings.MOCK_WEBHOOK_SECRET == "mock-webhook-secret" and settings.PAYMENT_GATEWAY == "mock":
        out.append(Warning("MOCK_WEBHOOK_SECRET is the default value.", id="store.W004"))
    return out
