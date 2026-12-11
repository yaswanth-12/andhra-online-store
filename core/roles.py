"""Back-office roles (B1). Each role is a Django group with model permissions."""

ALL = ("view", "add", "change", "delete")
VIEW = ("view",)

ROLES = {
    "Super Admin": "__all__",
    "Product Manager": {
        "catalog.category": ALL, "catalog.product": ALL, "catalog.variant": ALL, "catalog.productimage": ALL,
        "catalog.dietarytag": ALL, "catalog.productavailability": ALL, "catalog.stockbatch": ALL,
        "catalog.stockmovement": ("view", "add"), "catalog.review": ALL,
        "locations.pincode": ALL, "locations.pingroup": ALL, "locations.deliveryslot": ALL,
        "locations.notifysignup": VIEW, "core.stocklocation": VIEW,
        "orders.view_dashboard": ("",), "content.banner": ALL, "content.post": ALL, "orders.coupon": ALL,
    },
    "Order Manager": {
        "orders.order": ("view", "change"), "orders.orderitem": VIEW, "orders.orderstatushistory": VIEW,
        "orders.paymentattempt": VIEW, "orders.customerrequest": ("view", "change"), "orders.webhookevent": VIEW,
        "locations.pincode": VIEW, "catalog.product": VIEW, "catalog.variant": VIEW, "catalog.stockbatch": VIEW,
        "orders.view_dashboard": ("",), "orders.manage_orders": ("",), "orders.refund_order": ("",),
        "orders.plan_routes": ("",), "orders.export_orders": ("",), "orders.refund": VIEW,
        "logistics.route": ALL, "logistics.routestop": ALL, "accounts.user": VIEW,
    },
    "Delivery Staff": {
        # Only assigned orders and routes, through the delivery screens (B5).
        "orders.deliver_orders": ("",),
    },
    "Support Staff": {
        "orders.order": ("view", "change"), "orders.orderitem": VIEW, "orders.orderstatushistory": VIEW,
        "orders.customerrequest": ("view", "change"), "accounts.user": VIEW, "accounts.address": VIEW,
        "catalog.product": VIEW, "catalog.variant": VIEW, "locations.pincode": VIEW,
        "orders.view_dashboard": ("",),
    },
    "Accountant or Viewer": {
        "orders.order": VIEW, "orders.orderitem": VIEW, "orders.paymentattempt": VIEW, "orders.coupon": VIEW,
        "orders.customerrequest": VIEW, "catalog.stockbatch": VIEW, "catalog.stockmovement": VIEW,
        "core.auditlog": VIEW, "orders.refund": VIEW,
        "orders.view_dashboard": ("",), "orders.view_reports": ("",), "orders.export_orders": ("",),
    },
}


def sync_roles():
    from django.contrib.auth.models import Group, Permission

    for name, spec in ROLES.items():
        group, _ = Group.objects.get_or_create(name=name)
        if spec == "__all__":
            group.permissions.set(Permission.objects.all())
            continue
        perms = []
        for label, actions in spec.items():
            app, model = label.split(".")
            for act in actions:
                codename = f"{act}_{model}" if act else model
                p = Permission.objects.filter(content_type__app_label=app, codename=codename).first()
                if p:
                    perms.append(p)
        group.permissions.set(perms)
    return list(ROLES)


STAFF_ROLES = [r for r in ROLES if r != "Delivery Staff"]
