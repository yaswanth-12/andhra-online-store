"""Emails to the notification list when a PIN code becomes Active (B4.12, C4 9)."""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from core import audit
from core.models import SiteSettings

from .models import NotifySignup


def pending_subscribers(pin_code):
    return NotifySignup.objects.filter(pincode=pin_code, consent=True, unsubscribed_at__isnull=True, notified_at__isnull=True)


def render_launch_email(pin, signup):
    ctx = {"pin": pin, "signup": signup, "site": SiteSettings.get(), "shop_url": settings.SITE_URL + "/shop/",
           "unsubscribe_url": signup.unsubscribe_url()}
    subject = f"Delivery has started in {pin.area_name} ({pin.code})"
    return subject, render_to_string("emails/launch.txt", ctx), render_to_string("emails/launch.html", ctx)


def send_launch_emails(pin, user=None, actor=""):
    sent = 0
    for signup in pending_subscribers(pin.code):
        subject, text, html = render_launch_email(pin, signup)
        msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [signup.email],
                                     headers={"List-Unsubscribe": f"<{signup.unsubscribe_url()}>"})
        msg.attach_alternative(html, "text/html")
        msg.send()
        signup.notified_at = timezone.now()
        signup.save(update_fields=["notified_at"])
        audit.log("notify.send", signup, {"pincode": pin.code, "email": signup.email}, user=user, actor=actor)
        sent += 1
    return sent
