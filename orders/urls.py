from django.urls import path

from . import views

app_name = "orders"
urlpatterns = [
    path("cart/", views.cart_view, name="cart"),
    path("cart/add/", views.cart_add, name="cart_add"),
    path("cart/item/<int:item_id>/", views.cart_update, name="cart_update"),
    path("cart/item/<int:item_id>/remove/", views.cart_remove, name="cart_remove"),
    path("cart/widget/", views.cart_widget, name="cart_widget"),
    path("cart/fix/", views.cart_fix, name="cart_fix"),
    path("cart/coupon/", views.cart_coupon, name="cart_coupon"),
    path("checkout/", views.checkout, name="checkout"),
    path("orders/<str:number>/<str:token>/", views.order_detail, name="detail"),
    path("orders/<str:number>/<str:token>/status.json", views.order_status_json, name="status_json"),
    path("orders/<str:number>/<str:token>/pay/", views.order_pay, name="pay"),
    path("orders/<str:number>/<str:token>/invoice/", views.invoice, name="invoice"),
    path("orders/<str:number>/<str:token>/request/", views.order_request, name="request"),
    path("orders/<str:number>/<str:token>/reorder/", views.reorder, name="reorder"),
    path("pay/mock/<str:gateway_order_id>/", views.mock_gateway, name="mock_gateway"),
    path("pay/razorpay/<str:gateway_order_id>/", views.razorpay_checkout, name="razorpay_checkout"),
    path("pay/razorpay-return/", views.razorpay_return, name="razorpay_return"),
    path("webhooks/razorpay/", views.razorpay_webhook, name="razorpay_webhook"),
    path("webhooks/mock/", views.mock_webhook, name="mock_webhook"),
]
