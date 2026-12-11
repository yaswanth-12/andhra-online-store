from django.urls import path

from . import views_catalog as cat
from . import views_dashboard as dash
from . import views_map as mp
from . import views_orders as orders
from . import views_people as people

app_name = "backoffice"
urlpatterns = [
    path("", dash.dashboard, name="dashboard"),
    path("orders/", orders.order_list, name="orders"),
    path("orders/export.csv", orders.order_export, name="orders_export"),
    path("orders/changed.json", orders.orders_changed, name="orders_changed"),
    path("orders/<str:number>/", orders.order_detail, name="order"),
    path("orders/<str:number>/action/", orders.order_action, name="order_action"),
    path("orders/<str:number>/invoice/", orders.invoice, name="invoice"),
    path("orders/<str:number>/packing-slip/", orders.packing_slip, name="packing_slip"),
    path("map/", mp.order_map, name="map"),
    path("map/data.json", mp.map_data, name="map_data"),
    path("routes/", mp.route_list, name="routes"),
    path("routes/new/", mp.route_create, name="route_create"),
    path("routes/<int:pk>/", mp.route_detail, name="route"),
    path("routes/<int:pk>/update/", mp.route_update, name="route_update"),
    path("routes/<int:pk>/sheet.pdf", mp.route_pdf, name="route_pdf"),
    path("pins/", cat.pin_list, name="pins"),
    path("pins/new/", cat.pin_edit, name="pin_new"),
    path("pins/upload/", cat.pin_upload, name="pin_upload"),
    path("pins/copy/", cat.pin_copy, name="pin_copy"),
    path("pins/<int:pk>/", cat.pin_edit, name="pin_edit"),
    path("notify/", cat.notify_report, name="notify"),
    path("notify/<str:code>/", cat.notify_preview, name="notify_preview"),
    path("availability/", cat.matrix, name="matrix"),
    path("availability/set/", cat.matrix_set, name="matrix_set"),
    path("availability/default/", cat.product_default, name="product_default"),
    path("inventory/", cat.inventory, name="inventory"),
    path("customers/", people.customers, name="customers"),
    path("customers/<int:pk>/", people.customer_detail, name="customer"),
    path("reports/", people.reports, name="reports"),
    path("delivery/", people.delivery, name="delivery"),
    path("delivery/<str:number>/", people.delivery_update, name="delivery_update"),
]
