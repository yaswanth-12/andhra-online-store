from django.urls import path

from . import views

app_name = "catalog"
urlpatterns = [
    path("shop/", views.product_list, name="list"),
    path("search/suggest/", views.suggest, name="suggest"),
    path("p/<slug:slug>/", views.product_detail, name="detail"),
    path("p/<slug:slug>/review/", views.add_review, name="review"),
    path("p/<slug:slug>/favourite/", views.toggle_favourite, name="favourite"),
]
