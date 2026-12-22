"""
Integración con Mercado Pago (Checkout Pro).

Flujo:
1. `crear_preferencia(pedido)` arma la preferencia con los productos del pedido
   y devuelve la URL del checkout (init_point) a la que se redirige al cliente.
2. El cliente paga en Mercado Pago y vuelve al sitio (vista `retorno`).
3. Mercado Pago avisa al webhook. En ambos casos se llama a
   `procesar_pago(payment_id)`, que CONSULTA el pago a la API de Mercado Pago
   (nunca se confía en los parámetros de la URL) y, si está aprobado, confirma
   el pedido.

Sandbox vs. producción: lo define únicamente el Access Token (MP_ACCESS_TOKEN).
- Prueba: el Access Token de una *cuenta vendedora de prueba*, pagando con una
  *cuenta compradora de prueba*.
- Producción: el Access Token de producción de la cuenta real del vendedor.
"""

import hashlib
import hmac
import logging
from decimal import Decimal

import mercadopago
from django.conf import settings
from django.urls import reverse

from apps.orders import services
from apps.orders.models import Pedido

from .models import MetodoPago

logger = logging.getLogger(__name__)


class MercadoPagoError(Exception):
    pass


def _sdk():
    token = settings.MERCADOPAGO_ACCESS_TOKEN
    if not token:
        raise MercadoPagoError("Mercado Pago no está configurado (falta MP_ACCESS_TOKEN).")
    return mercadopago.SDK(token)


def esta_configurado():
    return bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def crear_preferencia(pedido, request_user=None):
    """Crea la preferencia de pago y devuelve la URL del checkout."""
    base = settings.SITE_URL
    retorno = base + reverse("payments:retorno")
    items = [
        {
            "id": str(d.variante_id),
            "title": f"{d.variante.producto.nombre} ({d.variante.talle}, {d.variante.color})"[:250],
            "quantity": d.cantidad,
            "currency_id": "ARS",
            "unit_price": float(d.precio_unitario),
        }
        for d in pedido.detalles.select_related("variante__producto")
    ]
    data = {
        "items": items,
        "external_reference": str(pedido.pk),
        "back_urls": {"success": retorno, "pending": retorno, "failure": retorno},
        "statement_descriptor": settings.MERCADOPAGO_STATEMENT_DESCRIPTOR[:22],
        "metadata": {"pedido_id": pedido.pk},
    }
    if request_user is not None and request_user.email:
        data["payer"] = {
            "email": request_user.email,
            "name": request_user.first_name,
            "surname": request_user.last_name,
        }
    # Mercado Pago sólo acepta auto_return y notification_url con URLs públicas
    # HTTPS. En local (http://127.0.0.1) se omiten y el pago se confirma al volver.
    if base.startswith("https://"):
        data["auto_return"] = "approved"
        data["notification_url"] = base + reverse("payments:webhook") + "?source_news=webhooks"

    resultado = _sdk().preference().create(data)
    status = resultado.get("status")
    respuesta = resultado.get("response") or {}
    if status not in (200, 201) or not respuesta.get("init_point"):
        logger.error("Mercado Pago rechazó la preferencia del pedido #%s: %s %s", pedido.pk, status, respuesta)
        raise MercadoPagoError(respuesta.get("message") or "No se pudo iniciar el pago con Mercado Pago.")
    logger.info("Preferencia %s creada para pedido #%s", respuesta.get("id"), pedido.pk)
    return respuesta["init_point"]


def procesar_pago(payment_id):
    """
    Consulta el pago en Mercado Pago y actualiza el pedido.
    Devuelve (pedido o None, status del pago).
    """
    resultado = _sdk().payment().get(payment_id)
    if resultado.get("status") != 200:
        logger.warning("No se pudo consultar el pago %s: %s", payment_id, resultado)
        return None, None

    pago = resultado["response"]
    status = pago.get("status")
    pedido = Pedido.objects.filter(pk=pago.get("external_reference") or 0).first()
    if pedido is None:
        logger.warning(
            "Pago %s sin pedido asociado (external_reference=%r)", payment_id, pago.get("external_reference")
        )
        return None, status

    if status == "approved":
        monto = Decimal(str(pago.get("transaction_amount") or 0))
        if pago.get("currency_id") != "ARS" or monto < pedido.total - Decimal("0.01"):
            logger.error(
                "Pago %s aprobado con monto/moneda inesperados para pedido #%s: %s %s (esperado %s ARS)",
                payment_id,
                pedido.pk,
                monto,
                pago.get("currency_id"),
                pedido.total,
            )
            return pedido, "monto_invalido"
        pedido = services.confirmar_pago(
            pedido.pk, MetodoPago.MERCADO_PAGO, monto=monto, referencia_externa=str(pago.get("id"))
        )
    else:
        logger.warning(
            "Pago %s del pedido #%s en estado %s (detalle: %s, titular: %s)",
            payment_id,
            pedido.pk,
            status,
            pago.get("status_detail"),
            ((pago.get("card") or {}).get("cardholder") or {}).get("name"),
        )
    return pedido, status


def firma_valida(request, data_id):
    """
    Valida el header x-signature que manda Mercado Pago en cada notificación.
    Docs: https://www.mercadopago.com.ar/developers/es/docs/your-integrations/notifications/webhooks

    Si no hay MP_WEBHOOK_SECRET configurado se acepta la notificación igual:
    no es un riesgo grave porque `procesar_pago` siempre consulta el pago real
    a la API de Mercado Pago antes de confirmar nada.
    """
    secreto = settings.MERCADOPAGO_WEBHOOK_SECRET
    if not secreto:
        return True

    partes = dict(p.strip().split("=", 1) for p in request.headers.get("x-signature", "").split(",") if "=" in p)
    ts, v1 = partes.get("ts"), partes.get("v1")
    if not ts or not v1:
        return False

    manifest = ""
    if data_id:
        manifest += f"id:{str(data_id).lower()};"
    request_id = request.headers.get("x-request-id")
    if request_id:
        manifest += f"request-id:{request_id};"
    manifest += f"ts:{ts};"

    esperado = hmac.new(secreto.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, v1)
