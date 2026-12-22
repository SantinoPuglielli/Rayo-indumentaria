from django.conf import settings
from django.db import models


class PedidoEstado(models.Model):
    # Nombres de los estados que usa el sistema (se crean en una migración).
    PENDIENTE_PAGO = "Pendiente de pago"
    PAGADO = "Pagado"
    ENVIADO = "Enviado"
    ENTREGADO = "Entregado"
    CANCELADO = "Cancelado"

    # Tipos: agrupan estados para los reportes.
    TIPO_INICIAL = "inicial"
    TIPO_EN_CURSO = "en_curso"
    TIPO_FINALIZADO = "finalizado"
    TIPO_CANCELADO = "cancelado"

    nombre = models.CharField(max_length=50)
    tipo = models.CharField(max_length=50)

    class Meta:
        verbose_name = "Estado de pedido"
        verbose_name_plural = "Estados de pedido"
        unique_together = (("nombre", "tipo"),)
        ordering = ["tipo", "nombre"]

    def __str__(self):
        return self.nombre

    @classmethod
    def obtener(cls, nombre):
        """Devuelve el estado con ese nombre (creándolo si no existe)."""
        tipos = {
            cls.PENDIENTE_PAGO: cls.TIPO_INICIAL,
            cls.PAGADO: cls.TIPO_EN_CURSO,
            cls.ENVIADO: cls.TIPO_EN_CURSO,
            cls.ENTREGADO: cls.TIPO_FINALIZADO,
            cls.CANCELADO: cls.TIPO_CANCELADO,
        }
        estado = cls.objects.filter(nombre=nombre).first()
        if estado is None:
            estado = cls.objects.create(nombre=nombre, tipo=tipos.get(nombre, cls.TIPO_EN_CURSO))
        return estado


class Pedido(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pedidos",
    )
    fecha = models.DateTimeField(auto_now_add=True)
    estado = models.ForeignKey("PedidoEstado", on_delete=models.PROTECT, related_name="pedidos")
    total = models.DecimalField(max_digits=12, decimal_places=2)
    direccion = models.CharField(max_length=255)
    # Datos de envío que el cliente confirma antes de pagar.
    envio_nombre = models.CharField("Recibe", max_length=150, blank=True)
    envio_dni = models.CharField("DNI de quien recibe", max_length=12, blank=True)
    envio_telefono = models.CharField("Teléfono de contacto", max_length=30, blank=True)
    numero_factura = models.CharField(max_length=50, unique=True, null=True, blank=True)
    metodo_pago = models.ForeignKey(
        "payments.MetodoPago",
        on_delete=models.PROTECT,
        related_name="pedidos",
        null=True,
        blank=True,
        verbose_name="Método de pago elegido",
    )
    descuento = models.DecimalField(
        "Descuento aplicado",
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Descuento por pagar con transferencia (ya restado del total).",
    )
    numero_seguimiento = models.CharField("Número de seguimiento", max_length=60, blank=True)
    # Evita descontar (o devolver) el stock dos veces.
    stock_descontado = models.BooleanField(default=False, editable=False)

    class Meta:
        verbose_name = "Pedido"
        verbose_name_plural = "Pedidos"
        indexes = [
            models.Index(fields=["usuario", "fecha"], name="idx_pedido_usuario_fecha"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(total__gte=0), name="ck_pedido_total_gte_0"),
        ]
        ordering = ["-fecha"]

    def __str__(self):
        return f"Pedido #{self.pk} - {self.usuario}"

    @property
    def esta_pagado(self):
        return self.estado.tipo in (PedidoEstado.TIPO_EN_CURSO, PedidoEstado.TIPO_FINALIZADO)

    PASOS = ["Pagado", "Preparando", "Enviado", "Entregado"]

    @property
    def telefono_contacto(self):
        if self.envio_telefono:
            return self.envio_telefono
        perfil = getattr(self.usuario, "perfil", None)
        return perfil.telefono if perfil else ""

    @property
    def whatsapp(self):
        """Número para un link wa.me (formato internacional, Argentina por defecto)."""
        import re

        digitos = re.sub(r"\D", "", self.telefono_contacto or "")
        if not digitos:
            return ""
        if digitos.startswith("54"):
            return digitos
        return "549" + digitos.lstrip("0")

    @property
    def subtotal(self):
        return self.total + self.descuento

    @property
    def cantidad_unidades(self):
        return sum(d.cantidad for d in self.detalles.all())

    @property
    def paso_actual(self):
        """Índice (0-3) del paso de seguimiento en el que está el pedido, o -1."""
        nombre = self.estado.nombre
        if nombre == PedidoEstado.PAGADO:
            return 1
        if nombre == PedidoEstado.ENVIADO:
            return 2
        if nombre == PedidoEstado.ENTREGADO:
            return 3
        return -1

    @property
    def clase_estado(self):
        return {
            PedidoEstado.PENDIENTE_PAGO: "pend",
            PedidoEstado.PAGADO: "paid",
            PedidoEstado.ENVIADO: "ship",
            PedidoEstado.ENTREGADO: "done",
            PedidoEstado.CANCELADO: "cancel",
        }.get(self.estado.nombre, "done")

    def calcular_total(self):
        total = sum(detalle.subtotal for detalle in self.detalles.all())
        self.total = total
        self.save(update_fields=["total"])
        return total


class PedidoDetalle(models.Model):
    pedido = models.ForeignKey("Pedido", on_delete=models.CASCADE, related_name="detalles")
    variante = models.ForeignKey("catalog.ProductoVariante", on_delete=models.PROTECT, related_name="pedido_detalles")
    cantidad = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        verbose_name = "Detalle de pedido"
        verbose_name_plural = "Detalles de pedido"
        indexes = [
            models.Index(fields=["pedido"], name="idx_pdet_pedido"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(cantidad__gt=0), name="ck_pdet_cantidad_gt_0"),
            models.CheckConstraint(
                condition=(models.Q(precio_unitario__isnull=True) | models.Q(precio_unitario__gte=0)),
                name="ck_pdet_pu_null_or_gte_0",
            ),
        ]

    def __str__(self):
        return f"{self.pedido} - {self.variante} x {self.cantidad}"

    @property
    def subtotal(self):
        if self.precio_unitario is not None:
            return self.cantidad * self.precio_unitario
        return 0
