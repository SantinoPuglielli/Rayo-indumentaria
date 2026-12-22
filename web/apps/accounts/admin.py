import contextlib

from django.contrib import admin

from .models import Funcion, PerfilUsuario, Rol, RolFuncion, UsuarioEstado

# Ocultamos todos los modelos de la app 'accounts' del panel de administración
#    (siguen existiendo, pero no se muestran en el menú lateral)
for model in (PerfilUsuario, UsuarioEstado, Rol, Funcion, RolFuncion):
    with contextlib.suppress(admin.sites.NotRegistered):
        admin.site.unregister(model)
