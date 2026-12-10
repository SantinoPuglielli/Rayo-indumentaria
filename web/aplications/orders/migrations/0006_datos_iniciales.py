"""Crea los estados de pedido y los métodos de pago que usa el sistema."""

from django.db import migrations

ESTADOS = [
    ("Pendiente de pago", "inicial"),
    ("Pagado", "en_curso"),
    ("Enviado", "en_curso"),
    ("Entregado", "finalizado"),
    ("Cancelado", "cancelado"),
]
METODOS = ["Mercado Pago", "Transferencia bancaria"]


def crear_datos(apps, schema_editor):
    PedidoEstado = apps.get_model("orders", "PedidoEstado")
    MetodoPagoEstado = apps.get_model("payments", "MetodoPagoEstado")
    MetodoPago = apps.get_model("payments", "MetodoPago")

    for nombre, tipo in ESTADOS:
        estado = PedidoEstado.objects.filter(nombre=nombre).first()
        if estado is None:
            PedidoEstado.objects.create(nombre=nombre, tipo=tipo)
        elif estado.tipo != tipo:
            # Bases viejas usaban otros tipos ("finalizado" para "Pagado", etc.).
            estado.tipo = tipo
            estado.save(update_fields=["tipo"])

    activo, _ = MetodoPagoEstado.objects.get_or_create(nombre="Activo")
    for nombre in METODOS:
        MetodoPago.objects.get_or_create(nombre=nombre, defaults={"estado": activo})


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0005_pedido_metodo_pago_pedido_stock_descontado_and_more"),
        ("payments", "0002_pago_estado_pago_referencia_externa"),
    ]

    operations = [migrations.RunPython(crear_datos, migrations.RunPython.noop)]
