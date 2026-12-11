"""Working-day calendar (B4.8). Monday to Saturday minus holidays, configurable."""
import datetime

from django.utils import timezone


def _holidays(start, end):
    from .models import Holiday

    return set(Holiday.objects.filter(date__gte=start, date__lte=end).values_list("date", flat=True))


def is_working_day(day, settings_obj=None, holidays=None):
    from .models import Holiday, SiteSettings

    s = settings_obj or SiteSettings.get()
    if day.weekday() not in s.working_weekday_set:
        return False
    if holidays is not None:
        return day not in holidays
    return not Holiday.objects.filter(date=day).exists()


def next_working_day(day, settings_obj=None):
    from .models import SiteSettings

    s = settings_obj or SiteSettings.get()
    hol = _holidays(day, day + datetime.timedelta(days=60))
    d = day + datetime.timedelta(days=1)
    while not is_working_day(d, s, hol):
        d += datetime.timedelta(days=1)
    return d


def add_working_days(day, n, settings_obj=None):
    from .models import SiteSettings

    s = settings_obj or SiteSettings.get()
    hol = _holidays(day, day + datetime.timedelta(days=60 + n * 3))
    d = day
    added = 0
    while added < n:
        d += datetime.timedelta(days=1)
        if is_working_day(d, s, hol):
            added += 1
    return d


def clock_start_day(moment=None, cutoff=None, settings_obj=None):
    """The working day on which the delivery clock starts for an order confirmed at `moment`.

    Orders after the same-day cut-off, or on a non-working day, start on the next working day.
    """
    from .models import SiteSettings

    s = settings_obj or SiteSettings.get()
    moment = timezone.localtime(moment or timezone.now())
    cutoff = cutoff or s.default_same_day_cutoff
    day = moment.date()
    if not is_working_day(day, s) or moment.time() > cutoff:
        return next_working_day(day, s)
    return day


def due_date(moment=None, promise_days=None, cutoff=None, settings_obj=None):
    """Due date = clock start + delivery promise in working days.

    Matches B4.8 acceptance criterion 1: a 2-day order is "due in 2 working days"
    (Normal) on its start day and "due on the next working day" (High) a day later.
    """
    from .models import SiteSettings

    s = settings_obj or SiteSettings.get()
    promise = promise_days if promise_days is not None else s.delivery_promise_days
    start = clock_start_day(moment, cutoff, s)
    return add_working_days(start, promise, s)
