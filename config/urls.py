from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Andhra Online Store back office"
admin.site.site_title = "Back office"
admin.site.index_title = "Back office"

urlpatterns = [
    path("backoffice/", admin.site.urls),
    path("", include("core.urls")),
    path("", include("locations.urls")),
    path("", include("catalog.urls")),
    path("", include("orders.urls")),
    path("account/", include("accounts.urls")),
    path("staff/", include("backoffice.urls")),
    path("", include("content.urls")),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
