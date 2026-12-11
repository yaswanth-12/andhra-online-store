"""Brand palette from settings (A3.11). Colours left at their defaults add no CSS."""


def _rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def _luminance(hex_colour):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (ch(c) for c in _rgb(hex_colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a, b, t):
    """t of the way from colour a to colour b."""
    ra, rb = _rgb(a), _rgb(b)
    return _hex(x + (y - x) * t for x, y in zip(ra, rb))


def css_variables(site):
    from .models import SiteSettings

    d = SiteSettings.BRAND_DEFAULTS
    if all(getattr(site, k).upper() == v.upper() for k, v in d.items()):
        return ""
    p, g, a = site.colour_primary, site.colour_secondary, site.colour_accent
    n, t, c = site.colour_neutral, site.colour_text, site.colour_support
    v = {
        "--maroon": p, "--maroon-dark": mix(p, "#000000", 0.23),
        "--gold": g, "--gold-soft": mix(g, "#FFFFFF", 0.7),
        "--green": a, "--green-soft": mix(a, "#FFFFFF", 0.87),
        "--cream": n, "--cream-deep": mix(n, t, 0.06),
        "--brown": t, "--brown-muted": mix(t, n, 0.22),
        "--charcoal": c, "--line": mix(n, t, 0.14),
    }
    return ":root{" + "".join(f"{k}:{val};" for k, val in v.items()) + "}"
