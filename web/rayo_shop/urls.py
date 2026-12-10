from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

from aplications.auditoria import views as auditoria_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("reports/", include("aplications.reports.urls")),
    path("", include("core.urls")),
    path("catalog/", include("aplications.catalog.urls")),
    path("cart/", include("aplications.cart.urls")),
    path("pago/", include("aplications.payments.urls", namespace="payments")),
    path("orders/", include("aplications.orders.urls")),
    path("accounts/", include("aplications.accounts.urls")),
    path("registros/", auditoria_views.auditoria_list, name="auditoria_list"),
]

# Archivos subidos (imágenes de productos). Con Cloudinary los sirve Cloudinary;
# sin Cloudinary los sirve Django (suficiente para una demo).
if settings.SERVE_MEDIA:
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
