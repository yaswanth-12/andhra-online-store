"""Transactional email for orders (A3.10): confirmation, dispatch, delivery, refund."""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from core.models import SiteSettings

log = logging.getLogger(__name__)

SUBJECTS = {
    "confirmation": "Order {number} confirmed",
    "dispatched": "Order {number} is on its way",
    "delivered": "Order {number} delivered",
    "refunded": "Refund for order {number}",
}


def send_order_email(order, kind):
    if not order.email:  # an account made with a mobile number may not have given an email
        return False
    ctx = {
        "order": order,
        "kind": kind,
        "site": SiteSettings.get(),
        "order_url": settings.SITE_URL + order.get_absolute_url(),
    }
    subject = SUBJECTS[kind].format(number=order.number)
    text = render_to_string("emails/order.txt", ctx)
    html = render_to_string("emails/order.html", ctx)
    msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [order.email])
    msg.attach_alternative(html, "text/html")
    try:
        msg.send()
    except Exception:  # never let email failure break payment processing
        log.exception("Failed to send %s email for %s", kind, order.number)
        return False
    return True
