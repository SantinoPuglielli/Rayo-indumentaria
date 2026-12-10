from django.db import models

class MetodoPagoEstado(models.Model):
    nombre = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name = "Estado de método de pago"
        verbose_name_plural = "Estados de método de pago"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class MetodoPago(models.Model):
    MERCADO_PAGO = "Mercado Pago"
    TRANSFERENCIA = "Transferencia bancaria"

    nombre = models.CharField(max_length=50, unique=True)
    estado = models.ForeignKey(MetodoPagoEstado, on_delete=models.PROTECT, related_name="metodos")

    class Meta:
        verbose_name = "Método de pago"
        verbose_name_plural = "Métodos de pago"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    @classmethod
    def obtener(cls, nombre):
        """Devuelve el método con ese nombre (creándolo activo si no existe)."""
        metodo = cls.objects.filter(nombre=nombre).first()
        if metodo is None:
            estado, _ = MetodoPagoEstado.objects.get_or_create(nombre="Activo")
            metodo = cls.objects.create(nombre=nombre, estado=estado)
        return metodo


class Pago(models.Model):
    pedido = models.ForeignKey("orders.Pedido", on_delete=models.CASCADE, related_name="pagos")
    metodo_pago = models.ForeignKey(MetodoPago, on_delete=models.PROTECT, related_name="pagos")
    fecha_pago = models.DateTimeField(auto_now_add=True)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    # ID del pago en Mercado Pago. Es único: así una notificación repetida
    # nunca registra el mismo pago dos veces.
    referencia_externa = models.CharField(max_length=64, unique=True, null=True, blank=True)
    estado = models.CharField(max_length=30, default="approved")

    class Meta:
        verbose_name = "Pago"
        verbose_name_plural = "Pagos"
        indexes = [
            models.Index(fields=["pedido"], name="idx_pago_pedido"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(monto__gte=0), name="ck_pago_monto_gte_0"),
        ]
        ordering = ["-fecha_pago"]

    def __str__(self):
        return f"Pago #{self.pk} - {self.metodo_pago} - ${self.monto}"


