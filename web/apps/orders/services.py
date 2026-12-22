"""
Lógica de negocio de pedidos: crear un pedido desde el carrito, confirmar el
pago (descontando stock) y cancelar.

Mercado Pago, la transferencia bancaria y el admin usan estas mismas funciones,
así el stock y los estados se manejan igual en todos lados.
"""

import logging
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import F

from apps.catalog.models import Producto, ProductoVariante
from apps.payments.models import MetodoPago, Pago

from . import avisos
from .models import Pedido, PedidoDetalle, PedidoEstado

logger = logging.getLogger(__name__)


class CarritoInvalido(Exception):
    """El carrito está vacío o pide más unidades de las que hay en stock."""


def _items_del_carrito(cart):
    """Convierte el carrito de la sesión en [(variante_id, cantidad)]."""
    if not isinstance(cart, dict) or not cart:
        raise CarritoInvalido("Tu carrito está vacío.")
    items = []
    for variante_id, item in cart.items():
        try:
            cantidad = int(item.get("qty", 0))
            items.append((int(variante_id), cantidad))
        except (TypeError, ValueError, AttributeError):
            continue
    items = [(v, c) for v, c in items if c > 0]
    if not items:
        raise CarritoInvalido("Tu carrito está vacío.")
    return items


def calcular_descuento(subtotal, metodo_nombre):
    """Descuento por transferencia (configurable con DESCUENTO_TRANSFERENCIA, en %)."""
    porcentaje = getattr(settings, "DESCUENTO_TRANSFERENCIA", 0) or 0
    if metodo_nombre != MetodoPago.TRANSFERENCIA or porcentaje <= 0:
        return Decimal("0.00")
    return (subtotal * Decimal(porcentaje) / Decimal(100)).quantize(Decimal("1"))


def cambiar_estado(pedido_id, nombre_estado, numero_seguimiento=None):
    """Cambia el estado de un pedido desde el panel manteniendo pagos y stock coherentes."""
    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().select_related("estado").get(pk=pedido_id)
        anterior = pedido.estado
        pedido.estado = PedidoEstado.obtener(nombre_estado)
        campos = ["estado"]
        if numero_seguimiento is not None:
            pedido.numero_seguimiento = numero_seguimiento.strip()
            campos.append("numero_seguimiento")
        pedido.save(update_fields=campos)
        sincronizar_estado(pedido, anterior)
    return pedido


@transaction.atomic
def crear_pedido_desde_carrito(usuario, cart, metodo_nombre, direccion):
    """
    Crea un Pedido "Pendiente de pago" con los productos del carrito.

    `direccion` puede ser un texto o el dict de `envio.para_pedido()` (con
    dirección, nombre, DNI y teléfono de quien recibe).

    Los precios se toman SIEMPRE de la base de datos (no de la sesión) y se
    verifica que haya stock suficiente. El stock se descuenta recién cuando
    el pago se confirma (ver `confirmar_pago`).
    """
    items = _items_del_carrito(cart)
    variantes = ProductoVariante.objects.select_related("producto").in_bulk([v for v, _ in items])

    lineas = []
    total = Decimal("0.00")
    for variante_id, cantidad in items:
        variante = variantes.get(variante_id)
        if variante is None:
            raise CarritoInvalido("Uno de los productos de tu carrito ya no está disponible.")
        if cantidad > variante.stock:
            raise CarritoInvalido(
                f"No hay stock suficiente de {variante.producto.nombre} "
                f"({variante.talle}, {variante.color}). Disponible: {variante.stock}."
            )
        total += variante.precio_venta * cantidad
        lineas.append((variante, cantidad))

    descuento = calcular_descuento(total, metodo_nombre)
    envio = direccion if isinstance(direccion, dict) else {"direccion": direccion}
    envio = {**envio, "direccion": envio.get("direccion") or "Sin dirección especificada"}
    pedido = Pedido.objects.create(
        usuario=usuario,
        estado=PedidoEstado.obtener(PedidoEstado.PENDIENTE_PAGO),
        total=total - descuento,
        descuento=descuento,
        metodo_pago=MetodoPago.obtener(metodo_nombre),
        **envio,
    )
    PedidoDetalle.objects.bulk_create(
        PedidoDetalle(pedido=pedido, variante=variante, cantidad=cantidad, precio_unitario=variante.precio_venta)
        for variante, cantidad in lineas
    )
    return pedido


def _descontar_stock(pedido):
    if pedido.stock_descontado:
        return
    for detalle in pedido.detalles.select_related("variante"):
        variante = ProductoVariante.objects.select_for_update().get(pk=detalle.variante_id)
        if variante.stock < detalle.cantidad:
            # El pago ya entró: registramos el pedido igual y avisamos en el log
            # para que el vendedor lo resuelva (reponer o devolver el dinero).
            logger.warning(
                "Stock insuficiente al confirmar pedido #%s: variante %s tiene %s y se pidieron %s",
                pedido.pk,
                variante.pk,
                variante.stock,
                detalle.cantidad,
            )
        variante.stock = max(variante.stock - detalle.cantidad, 0)
        variante.save(update_fields=["stock"])
        Producto.objects.filter(pk=variante.producto_id).update(compras=F("compras") + detalle.cantidad)
    pedido.stock_descontado = True
    pedido.save(update_fields=["stock_descontado"])


def _devolver_stock(pedido):
    if not pedido.stock_descontado:
        return
    for detalle in pedido.detalles.all():
        ProductoVariante.objects.filter(pk=detalle.variante_id).update(stock=F("stock") + detalle.cantidad)
    pedido.stock_descontado = False
    pedido.save(update_fields=["stock_descontado"])


@transaction.atomic
def confirmar_pago(pedido_id, metodo_nombre, monto=None, referencia_externa=None):
    """
    Marca el pedido como pagado, registra el Pago y descuenta el stock.

    Es idempotente: si se llama varias veces (por ejemplo, porque Mercado Pago
    manda la misma notificación más de una vez) sólo tiene efecto la primera.
    Devuelve el Pedido.
    """
    pedido = Pedido.objects.select_for_update().select_related("estado").get(pk=pedido_id)

    if referencia_externa and Pago.objects.filter(referencia_externa=referencia_externa).exists():
        return pedido
    if pedido.esta_pagado:
        return pedido

    metodo = MetodoPago.obtener(metodo_nombre)
    Pago.objects.create(
        pedido=pedido,
        metodo_pago=metodo,
        monto=pedido.total if monto is None else monto,
        referencia_externa=referencia_externa,
        estado="approved",
    )
    pedido.estado = PedidoEstado.obtener(PedidoEstado.PAGADO)
    pedido.metodo_pago = metodo
    pedido.save(update_fields=["estado", "metodo_pago"])
    _descontar_stock(pedido)
    logger.info("Pedido #%s pagado con %s (ref=%s)", pedido.pk, metodo.nombre, referencia_externa)
    if metodo.nombre == MetodoPago.MERCADO_PAGO:
        # Las transferencias las confirma el vendedor a mano: ahí no hace falta avisarle.
        avisos.avisar_venta(pedido.pk)
    return pedido


@transaction.atomic
def cancelar_pedido(pedido_id):
    """Cancela el pedido y, si ya se había descontado stock, lo devuelve."""
    pedido = Pedido.objects.select_for_update().get(pk=pedido_id)
    pedido.estado = PedidoEstado.obtener(PedidoEstado.CANCELADO)
    pedido.save(update_fields=["estado"])
    _devolver_stock(pedido)
    return pedido


def sincronizar_estado(pedido, estado_anterior):
    """
    Se llama cuando el admin cambia el estado a mano: mantiene el stock y los
    pagos coherentes con el nuevo estado.
    """
    nuevo = pedido.estado
    if estado_anterior and estado_anterior.pk == nuevo.pk:
        return
    if nuevo.tipo == PedidoEstado.TIPO_CANCELADO:
        _devolver_stock(pedido)
    elif nuevo.tipo in (PedidoEstado.TIPO_EN_CURSO, PedidoEstado.TIPO_FINALIZADO):
        if not pedido.pagos.exists():
            # Pago confirmado manualmente (por ejemplo, una transferencia).
            Pago.objects.create(
                pedido=pedido,
                metodo_pago=pedido.metodo_pago or MetodoPago.obtener(MetodoPago.TRANSFERENCIA),
                monto=pedido.total,
                estado="approved",
            )
        _descontar_stock(pedido)
