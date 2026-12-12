from django import template

from backoffice import help as bo_help

register = template.Library()


@register.inclusion_tag("backoffice/_page_help.html", takes_context=True)
def page_help(context, key=None):
    """Help panel for a back-office page. Defaults to the current URL name."""
    if key is None:
        match = getattr(context.get("request"), "resolver_match", None)
        key = match.url_name if match else ""
    return {"help": bo_help.get(key), "key": key}


# Record screens are titled with the same names the side menu uses.
NAV_TITLES = {
    "catalog.product": "Products and prices",
    "content.banner": "Banners and campaigns",
    "content.post": "Recipes and blog",
    "orders.coupon": "Coupons",
    "core.sitesettings": "Settings",
    "core.holiday": "Holidays",
    "accounts.user": "Staff and roles",
    "core.auditlog": "Audit log",
}


@register.simple_tag
def bo_section_title(opts):
    """The menu name for a record type, or its plural name."""
    if not opts:
        return ""
    return NAV_TITLES.get(f"{opts.app_label}.{opts.model_name}") or str(opts.verbose_name_plural).capitalize()
