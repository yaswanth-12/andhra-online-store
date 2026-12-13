from decimal import Decimal, InvalidOperation

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


def _indian_group(int_part: str) -> str:
    if len(int_part) <= 3:
        return int_part
    last3 = int_part[-3:]
    rest = int_part[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return ",".join(groups + [last3])


@register.filter
def inr(value, decimals=None):
    """Format a rupee amount with Indian digit grouping: 123456.5 -> ₹1,23,456.50"""
    if value in (None, ""):
        return ""
    try:
        d = Decimal(value).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return value
    sign = "-" if d < 0 else ""
    d = abs(d)
    int_part, frac = f"{d:.2f}".split(".")
    out = f"{sign}₹{_indian_group(int_part)}"
    if frac != "00" or decimals == "always":
        out += f".{frac}"
    return out


@register.simple_tag
def spice(level):
    level = int(level or 0)
    if level == 0:
        return format_html('<span class="muted small">Not spicy</span>')
    labels = {1: "Mild", 2: "Medium", 3: "Hot", 4: "Extra hot"}
    on = "".join("\U0001F336" for _ in range(level))
    return format_html('<span class="spice" title="{0}" aria-label="Spice level: {0}">{1}</span><span class="visually-hidden">{0}</span>', labels.get(level, ""), on)


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def stars(rating):
    r = max(0, min(5, int(round(float(rating or 0)))))
    return mark_safe(f'<span class="stars" aria-label="{r} out of 5 stars">' + "★" * r + "☆" * (5 - r) + "</span>")


@register.simple_tag(takes_context=True)
def query_with(context, **kwargs):
    q = context["request"].GET.copy()
    for k, v in kwargs.items():
        q[k] = v
    return q.urlencode()


@register.filter
def half(value):
    try:
        return Decimal(value) / 2
    except (InvalidOperation, TypeError, ValueError):
        return value


@register.filter
def cap(value, limit):
    """The smaller of two numbers: {{ stock|cap:20 }}."""
    try:
        return min(int(value), int(limit))
    except (TypeError, ValueError):
        return limit
