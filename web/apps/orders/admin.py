from django.contrib import admin, messages

from apps.payments.models import MetodoPago, Pago

from . import services
from .models import Pedido, PedidoDetalle


class PagoInline(admin.TabularInline):
    model = Pago
    extra = 0
    can_delete = False
    fields = ("fecha_pago", "metodo_pago", "monto", "estado", "referencia_externa")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


# -------------------------------------------
# 🔍 Vista detallada de productos del pedido
# -------------------------------------------
class PedidoDetalleInline(admin.TabularInline):
    model = PedidoDetalle
    extra = 0
    can_delete = False
    readonly_fields = (
        "get_producto",
        "get_talle",
        "get_color",
        "cantidad",
        "precio_unitario",
        "get_subtotal",
    )
    show_change_link = False

    def get_producto(self, obj):
        return obj.variante.producto.nombre

    get_producto.short_description = "Producto"

    def get_talle(self, obj):
        return obj.variante.talle

    get_talle.short_description = "Talle"

    def get_color(self, obj):
        return obj.variante.color

    get_color.short_description = "Color"

    def get_subtotal(self, obj):
        if obj.precio_unitario is not None:
            return f"${obj.cantidad * obj.precio_unitario:,.2f}"
        return "—"

    get_subtotal.short_description = "Subtotal"


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "usuario",
        "estado",
        "metodo_pago",
        "total",
        "direccion",
        "fecha",
        "numero_factura",
    )
    list_filter = ("estado", "metodo_pago", "fecha")
    search_fields = ("usuario__username", "numero_factura", "direccion")
    inlines = [PedidoDetalleInline, PagoInline]
    ordering = ("-fecha",)
    list_select_related = ("usuario", "estado", "metodo_pago")
    actions = ["confirmar_pago_transferencia", "cancelar_pedidos"]

    # El estado se puede editar (por ejemplo: Pagado -> Enviado -> Entregado).
    readonly_fields = (
        "usuario",
        "metodo_pago",
        "total",
        "direccion",
        "fecha",
    )

    def save_model(self, request, obj, form, change):
        estado_anterior = None
        if change and "estado" in form.changed_data:
            estado_anterior = Pedido.objects.get(pk=obj.pk).estado
        super().save_model(request, obj, form, change)
        if estado_anterior is not None:
            # Mantiene stock y pagos coherentes con el estado elegido.
            services.sincronizar_estado(obj, estado_anterior)

    @admin.action(description="Confirmar pago por transferencia (descuenta stock)")
    def confirmar_pago_transferencia(self, request, queryset):
        for pedido in queryset:
            services.confirmar_pago(pedido.pk, MetodoPago.TRANSFERENCIA)
        self.message_user(request, f"{queryset.count()} pedido(s) marcados como pagados.", messages.SUCCESS)

    @admin.action(description="Cancelar pedidos (devuelve stock si correspondía)")
    def cancelar_pedidos(self, request, queryset):
        for pedido in queryset:
            services.cancelar_pedido(pedido.pk)
        self.message_user(request, f"{queryset.count()} pedido(s) cancelados.", messages.WARNING)

    # Mantener deshabilitados: agregar, eliminar
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


@admin.register(PedidoDetalle)
class PedidoDetalleAdmin(admin.ModelAdmin):
    list_display = (
        "pedido",
        "get_producto",
        "get_talle",
        "get_color",
        "cantidad",
        "precio_unitario",
        "get_subtotal",
    )
    search_fields = ("pedido__id", "variante__producto__nombre")
    ordering = ("-pedido",)
    readonly_fields = (
        "pedido",
        "get_producto",
        "get_talle",
        "get_color",
        "cantidad",
        "precio_unitario",
        "get_subtotal",
    )

    def get_producto(self, obj):
        return obj.variante.producto.nombre

    get_producto.short_description = "Producto"

    def get_talle(self, obj):
        return obj.variante.talle

    get_talle.short_description = "Talle"

    def get_color(self, obj):
        return obj.variante.color

    get_color.short_description = "Color"

    def get_subtotal(self, obj):
        if obj.precio_unitario is not None:
            return f"${obj.cantidad * obj.precio_unitario:,.2f}"
        return "—"

    get_subtotal.short_description = "Subtotal"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
