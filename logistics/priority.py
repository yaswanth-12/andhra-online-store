"""Order priority (B4.8).

Due date = clock start (confirmation, moved to the next working day after the
cut-off or on a non-working day) + delivery promise in working days.

  Urgent  due today or overdue and not dispatched; perishable and due within
          1 working day; or express delivery              -> red
  High    due on the next working day; or perishable with a
          2-working-day deadline                          -> amber
  Normal  due in 2+ working days, not perishable          -> green

Re-evaluated whenever an order changes status or the map refreshes.
Changes are written to the audit log.
"""
import datetime

from django.utils import timezone

from core import audit
from core.models import Holiday, SiteSettings
from core.workdays import due_date, is_working_day

ACTIVE_STATUSES = ("confirmed", "packed", "assigned", "dispatched", "rescheduled", "failed")
NOT_DISPATCHED = ("confirmed", "packed", "assigned", "rescheduled", "failed")
RANK = {"urgent": 0, "high": 1, "normal": 2, "": 3}
COLOURS = {"urgent": "#C62828", "high": "#E0A100", "normal": "#2E7D32", "": "#777777"}


def working_days_until(today, due, settings_obj=None):
    """0 if due today, 1 if due next working day, negative if overdue."""
    s = settings_obj or SiteSettings.get()
    if due == today:
        return 0
    lo, hi = (today, due) if due > today else (due, today)
    hol = set(Holiday.objects.filter(date__gt=lo, date__lte=hi).values_list("date", flat=True))
    n = 0
    d = lo
    while d < hi:
        d += datetime.timedelta(days=1)
        if is_working_day(d, s, hol):
            n += 1
    return n if due > today else -max(n, 1)


def compute_due_date(order):
    s = SiteSettings.get()
    promise = s.express_promise_days if order.is_express else order.pincode.promise_days()
    return due_date(order.confirmed_at or order.paid_at or order.placed_at, promise, order.pincode.cutoff(), s)


def compute_priority(order, today=None, settings_obj=None):
    if order.status not in ACTIVE_STATUSES or order.due_date is None:
        return ""
    s = settings_obj or SiteSettings.get()
    today = today or timezone.localdate()
    days = working_days_until(today, order.due_date, s)
    perishable = order.is_perishable
    if order.is_express:
        return "urgent"
    if days <= 0 and order.status in NOT_DISPATCHED:
        return "urgent"
    if days <= 0:
        return "urgent"
    if perishable and days <= 1:
        return "urgent"
    if days == 1 or (perishable and days == 2):
        return "high"
    return "normal"


def refresh_priority(order, today=None, actor="priority rules"):
    """Recalculate and save; returns True if it changed."""
    if order.due_date is None and order.status in ACTIVE_STATUSES:
        order.due_date = compute_due_date(order)
        order.save(update_fields=["due_date"])
    new = compute_priority(order, today)
    if new != order.priority:
        old = order.priority
        order.priority = new
        order.save(update_fields=["priority"])
        audit.log("order.priority", order, {"priority": {"from": old, "to": new}}, actor=actor)
        return True
    return False


def refresh_all(queryset=None, today=None):
    from orders.models import Order

    qs = queryset if queryset is not None else Order.objects.filter(status__in=ACTIVE_STATUSES)
    changed = 0
    for o in qs.select_related("pincode").prefetch_related("items"):
        changed += refresh_priority(o, today)
    return changed


def sort_key(order):
    return (RANK.get(order.priority, 3), order.confirmed_at or order.placed_at)
