import contextlib

from django.contrib import admin

from .models import CarritoEstado

# El carrito se guarda en la sesión; sus tablas técnicas no se muestran en el admin.
for model in (CarritoEstado,):
    with contextlib.suppress(admin.sites.NotRegistered):
        admin.site.unregister(model)
