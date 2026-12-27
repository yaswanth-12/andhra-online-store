"""PIN register, availability matrix, inventory, notify list (B4.2, B4.3, B4.6, B4.12)."""
import csv
import datetime
import io
from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.forms import inlineformset_factory
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalog.models import Product, ProductAvailability, StockBatch, StockMovement, Variant
from core import audit
from core.models import SiteSettings, StockLocation
from locations.models import DeliverySlot, NotifySignup, PinCode, PinGroup, PinHistory
from locations.notify import pending_subscribers, render_launch_email, send_launch_emails

from .access import staff_perm
from .views_dashboard import stock_alerts

# ---------------------------------------------------------------- PIN codes

PIN_FIELDS = ["code", "city", "area_name", "group", "status", "delivery_charge", "free_delivery_threshold",
              "estimated_delivery_days", "same_day_cutoff", "delivery_method", "offers_slots", "centroid_lat", "centroid_lng"]


class PinForm(forms.ModelForm):
    class Meta:
        model = PinCode
        fields = PIN_FIELDS
        widgets = {"same_day_cutoff": forms.TimeInput(attrs={"type": "time"})}
        labels = {
            "code": "PIN code", "area_name": "Area name", "group": "PIN group",
            "free_delivery_threshold": "Free delivery above (₹)", "delivery_charge": "Delivery charge (₹)",
            "estimated_delivery_days": "Delivery time (working days)", "same_day_cutoff": "Order cut-off time",
            "offers_slots": "Let customers choose a delivery slot", "centroid_lat": "Map centre latitude",
            "centroid_lng": "Map centre longitude",
        }
        help_texts = {
            "group": "Lets you switch products on or off for several PIN codes at once.",
            "free_delivery_threshold": "Orders at or above this value get free delivery. Leave blank to always charge.",
            "estimated_delivery_days": "Leave blank to use the store-wide promise from Settings.",
            "same_day_cutoff": "Orders after this time count from the next working day. Blank uses the store-wide cut-off.",
            "offers_slots": "Customers pick one of the time windows below at checkout.",
            "centroid_lat": "Middle of the area, for example 17.4483. Used for the map and address checks.",
            "centroid_lng": "For example 78.3915.",
        }


SlotFormSet = inlineformset_factory(PinCode, DeliverySlot, fields=["label", "start_time", "end_time", "is_active"], extra=1,
                                    widgets={"start_time": forms.TimeInput(attrs={"type": "time"}), "end_time": forms.TimeInput(attrs={"type": "time"})})


@staff_perm("locations.view_pincode")
def pin_list(request):
    signups = dict(NotifySignup.objects.filter(unsubscribed_at__isnull=True).values_list("pincode").annotate(n=Count("id")))
    pins = PinCode.objects.select_related("group").annotate(open_orders=Count("orders", filter=Q(orders__status__in=["paid", "confirmed", "packed", "assigned", "dispatched", "rescheduled", "failed"])))
    q = request.GET.get("q", "").strip()
    if q:
        pins = pins.filter(Q(code__startswith=q) | Q(area_name__icontains=q) | Q(city__icontains=q))
    if request.GET.get("status"):
        pins = pins.filter(status=request.GET["status"])
    rows = [(p, signups.get(p.code, 0)) for p in pins]
    known = set(PinCode.objects.values_list("code", flat=True))
    unknown_demand = [(code, n) for code, n in sorted(signups.items(), key=lambda t: -t[1]) if code not in known]
    return render(request, "backoffice/pins.html", {"rows": rows, "unknown_demand": unknown_demand, "q": q,
                                                     "statuses": PinCode.STATUS_CHOICES, "all_pins": PinCode.objects.select_related("group").order_by("code")})


@staff_perm("locations.change_pincode", "locations.add_pincode")
def pin_edit(request, pk=None):
    pin = get_object_or_404(PinCode, pk=pk) if pk else None
    before = audit.model_snapshot(pin) if pin else {}
    form = PinForm(request.POST or None, instance=pin)
    formset = SlotFormSet(request.POST or None, instance=pin or PinCode())
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            pin = form.save()
            formset.instance = pin
            formset.save()
        after = audit.model_snapshot(pin)
        audit.log("pincode.change" if before else "pincode.create", pin, audit.diff(before, after) if before else after, user=request.user)
        old = before.get("status")
        if old and old != pin.status and pin.status == PinCode.INACTIVE:
            messages.warning(request, "PIN set to Inactive: new orders are blocked and open orders were flagged for review.")
        if old != pin.status and pin.status == PinCode.ACTIVE and pending_subscribers(pin.code).exists() and not SiteSettings.get().notify_auto_send:
            messages.info(request, "This PIN is now Active. Preview and send the launch email to its subscribers.")
            return redirect("backoffice:notify_preview", pin.code)
        messages.success(request, f"PIN code {pin.code} saved.")
        return redirect("backoffice:pins")
    return render(request, "backoffice/pin_form.html", {"form": form, "formset": formset, "pin": pin})


@require_POST
@staff_perm("locations.change_pincode")
def pin_copy(request):
    """Copy delivery settings and slots from one PIN code to others (B4.2)."""
    src = get_object_or_404(PinCode, pk=request.POST.get("source"))
    targets = PinCode.objects.filter(pk__in=request.POST.getlist("targets")).exclude(pk=src.pk)
    if not targets.exists():
        messages.warning(request, "Pick at least one PIN code to copy to.")
        return redirect("backoffice:pins")
    fields = ["delivery_charge", "free_delivery_threshold", "estimated_delivery_days", "same_day_cutoff", "delivery_method", "offers_slots", "group"]
    if request.POST.get("include_status"):
        fields.append("status")
    n = 0
    for t in targets:
        before = audit.model_snapshot(t)
        for f in fields:
            setattr(t, f, getattr(src, f))
        t.save()
        if request.POST.get("include_slots"):
            t.slots.all().delete()
            for sl in src.slots.all():
                DeliverySlot.objects.create(pincode=t, label=sl.label, start_time=sl.start_time, end_time=sl.end_time, is_active=sl.is_active)
        if request.POST.get("include_availability"):
            t.availability_rules.all().delete()
            for r in src.availability_rules.all():
                ProductAvailability.objects.create(product=r.product, variant=r.variant, pincode=t, is_available=r.is_available, price_override=r.price_override)
        audit.log("pincode.copy_settings", t, {"from": src.code, "changes": audit.diff(before, audit.model_snapshot(t))}, user=request.user)
        n += 1
    messages.success(request, f"Copied settings from {src.code} to {n} PIN code(s).")
    return redirect("backoffice:pins")


CSV_HELP = "code,city,area_name,group,status,delivery_charge,free_delivery_threshold,estimated_delivery_days,same_day_cutoff,delivery_method,offers_slots,centroid_lat,centroid_lng"


@staff_perm("locations.add_pincode")
def pin_upload(request):
    """Bulk upload by CSV (B4.2). Existing codes are updated; new codes are created."""
    results = None
    if request.method == "POST" and request.FILES.get("file"):
        text = io.TextIOWrapper(request.FILES["file"], encoding="utf-8-sig")
        reader = csv.DictReader(text)
        results = {"created": 0, "updated": 0, "errors": []}
        for i, row in enumerate(reader, start=2):
            row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            data = {f: row.get(f, "") for f in PIN_FIELDS if f in row}
            if "group" in data:
                g = data.pop("group")
                data["group"] = PinGroup.objects.get_or_create(name=g, defaults={"city": row.get("city", "")})[0].pk if g else None
            if "status" in data:
                data["status"] = data["status"].lower().replace(" ", "_")
            if "offers_slots" in data:
                data["offers_slots"] = data["offers_slots"].lower() in ("1", "true", "yes", "y")
            pin = PinCode.objects.filter(code=data.get("code", "")).first()
            base = {f: getattr(pin, f) for f in PIN_FIELDS} if pin else {}
            if pin and base.get("group") is not None:
                base["group"] = base["group"].pk
            defaults = {} if pin else {"status": PinCode.COMING_SOON, "delivery_charge": "0", "delivery_method": PinCode.OWN_STAFF}
            merged = {**defaults, **{k: v for k, v in base.items() if v is not None}, **{k: v for k, v in data.items() if v not in ("",)}}
            form = PinForm(merged, instance=pin)
            if form.is_valid():
                before = audit.model_snapshot(pin) if pin else {}
                obj = form.save()
                audit.log("pincode.csv", obj, audit.diff(before, audit.model_snapshot(obj)) if pin else audit.model_snapshot(obj), user=request.user)
                results["updated" if pin else "created"] += 1
            else:
                results["errors"].append(f"Line {i} ({data.get('code', '?')}): " + "; ".join(f"{k}: {', '.join(v)}" for k, v in form.errors.items()))
    return render(request, "backoffice/pin_upload.html", {"results": results, "csv_help": CSV_HELP})


# ---------------------------------------------------------------- notify list


@staff_perm("locations.view_notifysignup", "locations.change_pincode")
def notify_report(request):
    rows = (NotifySignup.objects.values("pincode").annotate(
        total=Count("id"), active=Count("id", filter=Q(unsubscribed_at__isnull=True)),
        notified=Count("id", filter=Q(notified_at__isnull=False))).order_by("-active"))
    pins = {p.code: p for p in PinCode.objects.all()}
    searches = dict(PinHistory.objects.exclude(status_at_time="active").values_list("pincode").annotate(n=Count("id")))
    table = [{"code": r["pincode"], "pin": pins.get(r["pincode"]), "total": r["total"], "active": r["active"],
              "notified": r["notified"], "searches": searches.get(r["pincode"], 0)} for r in rows]
    for code, n in searches.items():
        if code not in {t["code"] for t in table}:
            table.append({"code": code, "pin": pins.get(code), "total": 0, "active": 0, "notified": 0, "searches": n})
    table.sort(key=lambda t: -(t["active"] * 3 + t["searches"]))
    return render(request, "backoffice/notify.html", {"table": table, "auto": SiteSettings.get().notify_auto_send})


@staff_perm("locations.change_pincode")
def notify_preview(request, code):
    pin = get_object_or_404(PinCode, code=code)
    subs = pending_subscribers(code)
    if request.method == "POST":
        if pin.status != PinCode.ACTIVE:
            messages.error(request, "Emails can only be sent once the PIN code is Active.")
        else:
            n = send_launch_emails(pin, user=request.user)
            messages.success(request, f"Sent {n} email(s) for {pin.code}.")
        return redirect("backoffice:notify")
    preview = render_launch_email(pin, subs.first() or NotifySignup(pincode=code, email="customer@example.com"))
    return render(request, "backoffice/notify_preview.html", {"pin": pin, "count": subs.count(), "subject": preview[0], "html": preview[2]})


# ---------------------------------------------------------------- availability matrix


@staff_perm("catalog.view_productavailability", "catalog.change_productavailability")
def matrix(request):
    """Products against PIN codes or PIN groups (B4.3). Each cell: default, on, or off."""
    by = request.GET.get("by", "group")
    cols = list(PinGroup.objects.all()) if by == "group" else list(PinCode.objects.exclude(status=PinCode.INACTIVE))
    products = Product.objects.filter(is_deleted=False).select_related("category")
    key = "pin_group_id" if by == "group" else "pincode_id"
    rules = {(r.product_id, getattr(r, key)): r for r in ProductAvailability.objects.filter(variant__isnull=True, **{f"{key}__isnull": False})}
    grid = []
    for p in products:
        cells = []
        for c in cols:
            r = rules.get((p.id, c.id))
            state = "default" if r is None else ("on" if r.is_available else "off")
            effective = p.available_everywhere if r is None else r.is_available
            cells.append({"col": c, "state": state, "effective": effective, "price": r.price_override if r else None})
        grid.append({"product": p, "cells": cells})
    return render(request, "backoffice/matrix.html", {"grid": grid, "cols": cols, "by": by,
                                                       "can_edit": request.user.has_perm("catalog.change_productavailability")})


@require_POST
@staff_perm("catalog.change_productavailability")
def matrix_set(request):
    by = request.POST.get("by", "group")
    product = get_object_or_404(Product, pk=request.POST.get("product"))
    state = request.POST.get("state")
    field = "pin_group" if by == "group" else "pincode"
    target = get_object_or_404(PinGroup if by == "group" else PinCode, pk=request.POST.get("col"))
    rule = ProductAvailability.objects.filter(product=product, variant__isnull=True, **{field: target}).first()
    before = {"state": "default" if rule is None else ("on" if rule.is_available else "off")}
    if state == "default":
        if rule and rule.price_override is None:
            rule.delete()
        elif rule:
            rule.is_available = True
            rule.save()
    elif state in ("on", "off"):
        if rule is None:
            rule = ProductAvailability(product=product, **{field: target})
        rule.is_available = state == "on"
        rule.save()
    if "price" in request.POST:
        price = request.POST.get("price", "").strip()
        try:
            new_price = Decimal(price) if price else None
        except InvalidOperation:
            return JsonResponse({"ok": False, "error": "Enter the price as a number, for example 120 or 120.50."}, status=400)
        if rule is None:
            rule = ProductAvailability(product=product, **{field: target}, is_available=True)
        rule.price_override = new_price
        rule.save()
    audit.log("availability.set", product, {"target": str(target), "from": before, "to": {"state": state, "price": request.POST.get("price")}}, user=request.user)
    effective = product.available_everywhere if state == "default" else state == "on"
    return JsonResponse({"ok": True, "state": state, "effective": effective})


@require_POST
@staff_perm("catalog.change_product")
def product_default(request):
    """Toggle "available everywhere by default" for a product (B4.3)."""
    p = get_object_or_404(Product, pk=request.POST.get("product"))
    p.available_everywhere = request.POST.get("value") == "1"
    p.save(update_fields=["available_everywhere", "updated_at"])
    audit.log("product.default_availability", p, {"available_everywhere": p.available_everywhere}, user=request.user)
    return redirect(request.META.get("HTTP_REFERER") or "backoffice:matrix")


# ---------------------------------------------------------------- inventory


class ReceiveForm(forms.Form):
    variant = forms.ModelChoiceField(queryset=Variant.objects.filter(is_active=True).select_related("product"))
    batch_code = forms.CharField(max_length=40)
    quantity = forms.IntegerField(min_value=1)
    manufactured_on = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    best_before = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    unit_cost = forms.DecimalField(required=False, max_digits=10, decimal_places=2)
    location = forms.ModelChoiceField(queryset=StockLocation.objects.all(), required=False)


class AdjustForm(forms.Form):
    batch = forms.ModelChoiceField(queryset=StockBatch.objects.select_related("variant__product"))
    quantity_change = forms.IntegerField(help_text="Negative to remove, positive to add.")
    reason = forms.ChoiceField(choices=[(StockMovement.WASTAGE, "Wastage"), (StockMovement.ADJUSTMENT, "Adjustment"),
                                        (StockMovement.CANCEL_RETURN, "Return to stock")])
    note = forms.CharField(max_length=255)


@staff_perm("catalog.view_stockbatch")
def inventory(request):
    s = SiteSettings.get()
    today = timezone.localdate()
    low, near = stock_alerts()
    variants = Variant.objects.filter(product__is_deleted=False).select_related("product__category").prefetch_related("batches__location")
    rows = []
    for v in variants:
        batches = list(v.batches.all())
        rows.append({"variant": v, "batches": batches, "sellable": v.sellable_stock(),
                     "expired": sum(b.quantity for b in batches if b.is_expired and b.quantity > 0)})
    receive = ReceiveForm(prefix="r")
    adjust = AdjustForm(prefix="a")
    if request.method == "POST":
        if request.POST.get("form") == "receive" and request.user.has_perm("catalog.add_stockbatch"):
            receive = ReceiveForm(request.POST, prefix="r")
            if receive.is_valid():
                d = receive.cleaned_data
                b = StockBatch.objects.create(variant=d["variant"], location=d["location"] or StockLocation.central(), batch_code=d["batch_code"],
                                              quantity=d["quantity"], manufactured_on=d["manufactured_on"], best_before=d["best_before"], unit_cost=d["unit_cost"])
                StockMovement.objects.create(batch=b, quantity_change=d["quantity"], reason=StockMovement.RECEIVED, note="Received", created_by=request.user)
                audit.log("stock.receive", b, {"quantity": d["quantity"], "best_before": str(d["best_before"])}, user=request.user)
                messages.success(request, f"Received {d['quantity']} of {d['variant']}.")
                return redirect("backoffice:inventory")
        elif request.POST.get("form") == "adjust" and request.user.has_perm("catalog.add_stockmovement"):
            adjust = AdjustForm(request.POST, prefix="a")
            if adjust.is_valid():
                d = adjust.cleaned_data
                with transaction.atomic():
                    b = StockBatch.objects.select_for_update().get(pk=d["batch"].pk)
                    if b.quantity + d["quantity_change"] < 0:
                        adjust.add_error("quantity_change", f"Only {b.quantity} in this batch.")
                    else:
                        b.quantity += d["quantity_change"]
                        b.save(update_fields=["quantity"])
                        StockMovement.objects.create(batch=b, quantity_change=d["quantity_change"], reason=d["reason"], note=d["note"], created_by=request.user)
                        audit.log("stock.adjust", b, {"change": d["quantity_change"], "reason": d["reason"], "note": d["note"]}, user=request.user)
                        messages.success(request, "Stock adjusted.")
                        return redirect("backoffice:inventory")
        else:
            messages.error(request, "You do not have permission to change stock.")
    return render(request, "backoffice/inventory.html", {
        "rows": rows, "low": low, "near": near, "receive": receive, "adjust": adjust, "today": today,
        "near_limit": today + datetime.timedelta(days=s.near_expiry_days), "low_threshold": s.low_stock_threshold,
        "movements": StockMovement.objects.select_related("batch__variant__product", "created_by", "order")[:30],
    })
