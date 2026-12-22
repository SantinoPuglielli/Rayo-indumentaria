from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve

urlpatterns = [
    # Admin técnico de Django (dirección configurable con ADMIN_URL)
    path(settings.ADMIN_URL, admin.site.urls),
    # Panel de administración de la tienda
    path("panel/", include("apps.panel.urls")),
    path("reports/", include("apps.reports.urls")),
    path("", include("core.urls")),
    path("catalog/", include("apps.catalog.urls")),
    path("cart/", include("apps.cart.urls")),
    path("pago/", include("apps.payments.urls", namespace="payments")),
    path("orders/", include("apps.orders.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("registros/", RedirectView.as_view(pattern_name="panel:registros", permanent=False)),
]

# Archivos subidos (imágenes de productos). Con Cloudinary los sirve Cloudinary;
# sin Cloudinary los sirve Django (suficiente para una demo).
if settings.SERVE_MEDIA:
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
