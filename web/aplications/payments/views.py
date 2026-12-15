import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from aplications.accounts.models import PerfilUsuario
from aplications.cart.views import _contexto_carrito
from aplications.orders import avisos, envio, services
from aplications.orders.models import Pedido, PedidoEstado

from . import servicio_mp
from .models import MetodoPago

logger = logging.getLogger(__name__)

SESION_PEDIDO_MP = "pedido_mp_pendiente"


def _perfil(user):
    perfil = PerfilUsuario.objects.filter(usuario=user).first()
    if perfil is None:
        from aplications.accounts.views import _obtener_perfil
        perfil = _obtener_perfil(user)
    return perfil


def _datos_envio(user):
    """Datos de envío para el pedido, o None si el cliente todavía no los completó."""
    perfil = _perfil(user)
    if not envio.completos(user, perfil):
        return None
    return envio.para_pedido(user, perfil)


def _pedir_datos_envio(request, metodo):
    messages.info(request, "Antes de pagar, completá tus datos para el envío.")
    return redirect(f"{reverse('payments:envio')}?metodo={metodo}")


# ===============================================================
# Paso previo al pago: datos de envío (obligatorios)
# ===============================================================
@login_required
def datos_envio(request):
    perfil = _perfil(request.user)
    metodo = request.POST.get("metodo") or request.GET.get("metodo") or ""
    contexto_carrito = _contexto_carrito(request)
    if not contexto_carrito["cart"]:
        messages.error(request, "Tu carrito está vacío.")
        return redirect("cart:view")
    if metodo not in ("mp", "tr"):
        metodo = "mp" if contexto_carrito["mp_disponible"] else "tr"

    datos, errores = envio.datos_actuales(request.user, perfil), {}
    if request.method == "POST":
        datos, errores = envio.validar(request.POST)
        if not errores:
            envio.guardar(request.user, perfil, datos)
            if metodo == "mp":
                return _iniciar_mercadopago(request)
            return _iniciar_transferencia(request)
        messages.error(request, "Revisá los datos marcados en rojo.")

    return render(request, "payments/envio.html", {
        **contexto_carrito,
        "datos": datos,
        "errores": errores,
        "metodo": metodo,
        "provincias": envio.PROVINCIAS,
    })


def _vaciar_carrito(request):
    request.session.pop("cart", None)
    request.session.modified = True


# ===============================================================
# Transferencia bancaria
# ===============================================================
@login_required
@require_POST
def pago_transferencia(request):
    """Crea el pedido a partir del carrito y muestra los datos de transferencia."""
    return _iniciar_transferencia(request)


def _iniciar_transferencia(request):
    datos = _datos_envio(request.user)
    if datos is None:
        return _pedir_datos_envio(request, "tr")
    try:
        pedido = services.crear_pedido_desde_carrito(
            request.user, request.session.get("cart"), MetodoPago.TRANSFERENCIA, datos
        )
    except services.CarritoInvalido as e:
        messages.error(request, str(e))
        return redirect("cart:view")

    _vaciar_carrito(request)
    avisos.avisar_venta(pedido.pk)
    # Redirigimos (patrón POST/Redirect/GET) para que recargar la página no
    # cree pedidos duplicados.
    return redirect("payments:transferencia_datos", pedido_id=pedido.pk)


@login_required
def transferencia_datos(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if pedido.usuario_id != request.user.id and not request.user.is_staff:
        return HttpResponseForbidden("No tenés permiso para ver este pedido.")
    context = {"pedido": pedido, "total": pedido.total, **settings.TRANSFERENCIA}
    return render(request, "payments/pago_transferencia.html", context)


# ===============================================================
# Mercado Pago: iniciar el pago
# ===============================================================
@login_required
@require_POST
def crear_preferencia(request):
    return _iniciar_mercadopago(request)


def _iniciar_mercadopago(request):
    if not servicio_mp.esta_configurado():
        messages.error(request, "El pago con Mercado Pago no está disponible en este momento.")
        return redirect("cart:view")
    datos = _datos_envio(request.user)
    if datos is None:
        return _pedir_datos_envio(request, "mp")

    # Si el cliente vuelve a intentar, cancelamos el pedido anterior que quedó
    # sin pagar (si después se aprueba igual, el webhook lo marca como pagado).
    anterior = request.session.pop(SESION_PEDIDO_MP, None)
    if anterior:
        previo = Pedido.objects.filter(
            pk=anterior, usuario=request.user, estado__tipo=PedidoEstado.TIPO_INICIAL
        ).first()
        if previo and not previo.pagos.exists():
            services.cancelar_pedido(previo.pk)

    try:
        pedido = services.crear_pedido_desde_carrito(
            request.user, request.session.get("cart"), MetodoPago.MERCADO_PAGO, datos
        )
    except services.CarritoInvalido as e:
        messages.error(request, str(e))
        return redirect("cart:view")

    try:
        init_point = servicio_mp.crear_preferencia(pedido, request.user)
    except Exception as e:  # error de red o respuesta inválida de Mercado Pago
        logger.exception("Error creando preferencia para pedido #%s", pedido.pk)
        services.cancelar_pedido(pedido.pk)
        messages.error(request, f"No se pudo iniciar el pago con Mercado Pago. {e}")
        return redirect("cart:view")

    request.session[SESION_PEDIDO_MP] = pedido.pk
    return redirect(init_point)


# ===============================================================
# Mercado Pago: vuelta del checkout
# ===============================================================
@require_GET
def retorno(request):
    """
    Pantalla a la que vuelve el cliente después de pagar. No confiamos en el
    `status` de la URL: consultamos el pago real a Mercado Pago.
    """
    payment_id = request.GET.get("payment_id") or request.GET.get("collection_id")
    pedido, status = None, request.GET.get("status") or request.GET.get("collection_status")

    if payment_id and payment_id != "null" and servicio_mp.esta_configurado():
        try:
            pedido, status = servicio_mp.procesar_pago(payment_id)
        except Exception:
            logger.exception("Error consultando el pago %s al volver del checkout", payment_id)

    if pedido is None:
        ref = request.GET.get("external_reference")
        if ref and ref.isdigit():
            pedido = Pedido.objects.filter(pk=ref).first()
    # Sólo mostramos el pedido a su dueño.
    if pedido and request.user.is_authenticated and pedido.usuario_id != request.user.id:
        pedido = None

    if pedido is not None and pedido.esta_pagado:
        _vaciar_carrito(request)
        request.session.pop(SESION_PEDIDO_MP, None)
        return render(request, "payments/success.html", {"pedido": pedido})
    if status in ("pending", "in_process", "authorized"):
        _vaciar_carrito(request)
        request.session.pop(SESION_PEDIDO_MP, None)
        return render(request, "payments/pending.html", {"pedido": pedido})
    return render(request, "payments/failure.html", {"pedido": pedido})


# ===============================================================
# Mercado Pago: notificaciones (webhook)
# ===============================================================
@csrf_exempt
@require_POST
def webhook(request):
    """
    Mercado Pago llama a esta URL cada vez que cambia un pago. Siempre hay que
    responder 200 rápido; si respondemos error, Mercado Pago reintenta.
    """
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        body = {}

    tipo = request.GET.get("type") or request.GET.get("topic") or body.get("type") or body.get("topic")
    data_id = (
        request.GET.get("data.id")
        or (body.get("data") or {}).get("id")
        or request.GET.get("id")
    )

    if tipo != "payment" or not data_id:
        return HttpResponse("ignored")

    if not servicio_mp.firma_valida(request, data_id):
        logger.warning("Webhook de Mercado Pago con firma inválida (data.id=%s)", data_id)
        return HttpResponse("invalid signature", status=401)

    try:
        servicio_mp.procesar_pago(data_id)
    except Exception:
        # Devolvemos 500 para que Mercado Pago reintente más tarde.
        logger.exception("Error procesando notificación del pago %s", data_id)
        return HttpResponse("error", status=500)
    return HttpResponse("OK")
