from django.contrib import admin

from .models import Pago


@admin.register(Pago)
class PagoAdmin(admin.ModelAdmin):
    list_display = ("id", "pedido", "metodo_pago", "monto", "estado", "referencia_externa", "fecha_pago")
    list_filter = ("metodo_pago", "estado", "fecha_pago")
    search_fields = ("pedido__id", "referencia_externa")
    list_select_related = ("pedido", "metodo_pago")

    # Los pagos los registra el sistema: en el admin son de sólo lectura.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
