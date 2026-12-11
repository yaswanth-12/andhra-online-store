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
