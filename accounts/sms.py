"""SMS sending for phone OTP. SMS/WhatsApp providers are a later phase (A3.10);
the console backend logs the message so phone OTP works in development."""
import logging

from django.conf import settings

log = logging.getLogger("accounts.sms")


def send_sms(phone, text):
    backend = settings.SMS_BACKEND
    if backend == "console":
        log.warning("SMS to %s: %s", phone, text)
        print(f"[SMS to {phone}] {text}")
        return True
    raise NotImplementedError(f"SMS backend {backend!r} is not configured yet.")
