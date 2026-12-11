from django.urls import path

from . import views

app_name = "content"
urlpatterns = [
    path("recipes/", views.post_list, name="list"),
    path("recipes/<slug:slug>/", views.post_detail, name="post"),
]
