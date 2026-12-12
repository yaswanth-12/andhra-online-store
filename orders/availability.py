"""One place that decides whether a cart can be bought, and fixes it when it cannot.

Used by the cart page, the checkout page, the Pay step and the payment retry, so every step
tells the customer the same thing: which items are out of stock, which have fewer units left
than they asked for, and which cannot be delivered to their PIN code.
"""
from dataclasses import dataclass

from .models import CartItem

OUT, SHORT, PIN, UNSOLD = "out", "short", "pin", "unsold"


@dataclass
class Issue:
    kind: str
    item_id: int | None
    variant_id: int
    name: str
    label: str
    requested: int
    available: int  # units that can still be bought (0 when out of stock)
    image: str = ""

    @property
    def title(self):
        return f"{self.name} ({self.label})"

    @property
    def can_reduce(self):
        return self.kind == SHORT and self.available > 0

    @property
    def headline(self):
        if self.kind == OUT:
            return "Out of stock"
        if self.kind == SHORT:
            return f"Only {self.available} left"
        if self.kind == PIN:
            return "Not available for your PIN code"
        return "No longer sold"

    @property
    def detail(self):
        if self.kind == SHORT:
            return f"You asked for {self.requested}, only {self.available} left."
        if self.kind == OUT:
            return f"You asked for {self.requested}."
        return ""

    @property
    def fix(self):
        return f"Reduce to {self.available}" if self.can_reduce else "Remove"


def issues_for(totals):
    """The items in a priced cart (orders.pricing.Totals) that cannot be bought as they are."""
    out = []
    for l in totals.lines:
        if l.deliverable:
            continue
        offer = l.offer
        p = l.variant.product
        if not offer.available:
            kind = {"stock": OUT, "pin": PIN}.get(offer.code, UNSOLD)
            avail = 0
        else:
            kind, avail = SHORT, max(0, offer.stock)
        try:
            image = p.primary_image.src
        except Exception:
            image = ""
        out.append(Issue(kind, l.item_id, l.variant.id, p.name, l.variant.label, l.quantity, avail, image))
    return out


def stock_issues(issues):
    return [i for i in issues if i.kind in (OUT, SHORT)]


def fix_cart(cart, issues):
    """Make the cart buyable: remove what is out of stock or unavailable, reduce the rest to what is left.
    Returns plain sentences describing each change."""
    notes = []
    for i in issues:
        item = CartItem.objects.filter(cart=cart, pk=i.item_id).first() if i.item_id else None
        if item is None:
            continue
        if i.can_reduce:
            item.quantity = i.available
            item.save(update_fields=["quantity"])
            notes.append(f"{i.title}: reduced to {i.available}, all that is left.")
        else:
            item.delete()
            why = {OUT: "is out of stock", PIN: "is not available for your PIN code", UNSOLD: "is no longer sold"}[i.kind]
            notes.append(f"{i.title} {why} and was removed.")
    return notes


def to_session(issues):
    """A copy small enough to keep in the session while we send the customer to another page."""
    return [dict(kind=i.kind, name=i.name, label=i.label, requested=i.requested, available=i.available, image=i.image)
            for i in issues]


def from_session(rows):
    return [Issue(r["kind"], None, 0, r["name"], r["label"], r["requested"], r["available"], r.get("image", "")) for r in rows or []]


def order_issues(order):
    """The same check for an order that already exists (payment retry). Its own hold is not counted against it."""
    from catalog.services import offers_for_variants, pin_info

    pinfo = pin_info(order.pincode.code)
    items = list(order.items.select_related("variant__product"))
    live = [i for i in items if i.variant is not None]
    offers = offers_for_variants([i.variant for i in live], pinfo, exclude_order=order)
    out = []
    for i in items:
        if i.variant is None:
            out.append(Issue(UNSOLD, None, 0, i.product_name, i.variant_label, i.quantity, 0))
            continue
        o = offers[i.variant_id]
        if not o.available:
            out.append(Issue({"stock": OUT, "pin": PIN}.get(o.code, UNSOLD), None, i.variant_id, i.product_name,
                             i.variant_label, i.quantity, 0))
        elif o.stock < i.quantity:
            out.append(Issue(SHORT, None, i.variant_id, i.product_name, i.variant_label, i.quantity, max(0, o.stock)))
    return out
