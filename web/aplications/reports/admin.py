from django.contrib import admin

# ✅ No usamos reverse() ni urls del admin aquí.
# Solo mostramos un enlace externo seguro.
admin.site.site_header = "Panel de Administración - Rayo Indumentaria"
admin.site.site_title = "Rayo Admin"

