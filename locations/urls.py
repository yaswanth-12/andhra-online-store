from django.urls import path

from . import views

app_name = "locations"
urlpatterns = [
    path("pincode/", views.set_pincode, name="set_pin"),
    path("pincode/later/", views.dismiss_pin_prompt, name="dismiss_pin"),
    path("location/reverse/", views.reverse_location, name="reverse_location"),
    path("notify/", views.notify_signup, name="notify"),
    path("unsubscribe/<str:token>/", views.unsubscribe, name="unsubscribe"),
]
