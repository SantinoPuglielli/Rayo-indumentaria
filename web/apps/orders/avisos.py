"""
Avisos al vendedor cada vez que entra una venta.

Hay dos canales y se usan los que estén configurados (los dos son gratis):

* Email, con la API de Resend (https://resend.com). Usamos una API por HTTPS
  porque el plan gratuito de Render no deja mandar mails por SMTP.
    RESEND_API_KEY        clave de Resend (empieza con "re_")
    AVISO_VENTAS_EMAIL    a quién avisar (podés poner varios separados por coma)
    AVISO_EMAIL_REMITENTE opcional; sin dominio propio dejá el de Resend

* WhatsApp, con CallMeBot (https://www.callmebot.com), que manda mensajes al
  WhatsApp propio de quien lo activa.
    AVISO_WHATSAPP_TELEFONO  número con código de país, ej: +5491123456789
    AVISO_WHATSAPP_APIKEY    la clave que te manda CallMeBot

Los avisos se mandan cuando el pedido ya quedó guardado y en segundo plano:
si un servicio falla o tarda, la compra del cliente no se ve afectada.
"""

import json
import logging
import threading
import urllib.parse
import urllib.request
from html import escape

from django.conf import settings
from django.db import transaction
from django.urls import reverse

logger = logging.getLogger(__name__)

TIMEOUT = 15
USER_AGENT = "RayoIndumentaria/1.0"


def _pesos(valor):
    return "$" + f"{valor:,.0f}".replace(",", ".")


def armar_mensaje(pedido):
    """Devuelve (asunto, texto, html) con el resumen del pedido."""
    from apps.payments.models import MetodoPago

    pagado = pedido.esta_pagado
    metodo = pedido.metodo_pago.nombre if pedido.metodo_pago else "-"
    if pagado:
        titulo = f"¡Nueva venta! Pedido #{pedido.pk} por {_pesos(pedido.total)}"
        estado = f"PAGADO con {metodo}"
    else:
        titulo = f"Nuevo pedido #{pedido.pk} por {_pesos(pedido.total)} (falta confirmar el pago)"
        estado = (
            "PENDIENTE: el cliente eligió transferencia. Cuando veas la plata en la cuenta, "
            "marcá el pedido como pagado en el panel."
            if metodo == MetodoPago.TRANSFERENCIA
            else f"PENDIENTE ({metodo})"
        )

    usuario = pedido.usuario
    nombre = pedido.envio_nombre or usuario.get_full_name() or usuario.username
    lineas = [
        f"• {d.cantidad} x {d.variante.producto.nombre} ({d.variante.color}, talle {d.variante.talle})"
        f" - {_pesos(d.subtotal)}"
        for d in pedido.detalles.select_related("variante__producto")
    ]
    link = f"{settings.SITE_URL}{reverse('panel:pedido', args=[pedido.pk])}"

    texto = "\n".join(
        [
            titulo,
            "",
            estado,
            "",
            "Productos:",
            *lineas,
            f"Total: {_pesos(pedido.total)}"
            + (f" (con {_pesos(pedido.descuento)} de descuento)" if pedido.descuento else ""),
            "",
            "Envío:",
            f"Recibe: {nombre}" + (f" (DNI {pedido.envio_dni})" if pedido.envio_dni else ""),
            f"Teléfono: {pedido.envio_telefono or '-'}",
            f"Dirección: {pedido.direccion}",
            f"Email: {usuario.email}",
            "",
            f"Ver el pedido: {link}",
        ]
    )

    filas = "".join(
        f"<tr><td style='padding:6px 0;border-bottom:1px solid #eee'>{escape(linea[2:])}</td></tr>" for linea in lineas
    )
    html = f"""
<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111">
  <div style="background:#0a0a0a;color:#fff;padding:18px 22px;border-bottom:4px solid #d0161e">
    <b style="font-size:20px">RAYO<span style="color:#d0161e">.</span></b>
  </div>
  <div style="padding:22px;border:1px solid #eee;border-top:0">
    <h2 style="margin:0 0 6px">{escape(titulo)}</h2>
    <p style="margin:0 0 18px;color:{"#127a3a" if pagado else "#b26b00"};font-weight:bold">{escape(estado)}</p>
    <table style="width:100%;border-collapse:collapse;font-size:14px">{filas}</table>
    <p style="font-size:16px;margin:14px 0 20px"><b>Total: {_pesos(pedido.total)}</b></p>
    <h3 style="margin:0 0 8px;font-size:15px">Datos de envío</h3>
    <p style="margin:0;font-size:14px;line-height:1.6">
      <b>{escape(nombre)}</b>{f" · DNI {escape(pedido.envio_dni)}" if pedido.envio_dni else ""}<br>
      Tel: {escape(pedido.envio_telefono or "-")}<br>
      {escape(pedido.direccion)}<br>
      {escape(usuario.email)}
    </p>
    <p style="margin:24px 0 0"><a href="{escape(link)}" style="background:#d0161e;color:#fff;padding:12px 18px;border-radius:8px;text-decoration:none;font-weight:bold">Ver el pedido en el panel</a></p>
  </div>
</div>"""
    return titulo, texto, html


def _post_json(url, datos, headers):
    req = urllib.request.Request(
        url,
        data=json.dumps(datos).encode(),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT, **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.status


def enviar_email(asunto, texto, html):
    clave = settings.RESEND_API_KEY
    destinos = [d.strip() for d in settings.AVISO_VENTAS_EMAIL.split(",") if d.strip()]
    if not clave or not destinos:
        return False
    _post_json(
        "https://api.resend.com/emails",
        {"from": settings.AVISO_EMAIL_REMITENTE, "to": destinos, "subject": asunto, "text": texto, "html": html},
        {"Authorization": f"Bearer {clave}"},
    )
    return True


def enviar_whatsapp(texto):
    telefono = settings.AVISO_WHATSAPP_TELEFONO
    clave = settings.AVISO_WHATSAPP_APIKEY
    if not telefono or not clave:
        return False
    query = urllib.parse.urlencode({"phone": telefono, "text": texto, "apikey": clave})
    req = urllib.request.Request(f"https://api.callmebot.com/whatsapp.php?{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.status == 200


def configurado():
    return bool(
        (settings.RESEND_API_KEY and settings.AVISO_VENTAS_EMAIL)
        or (settings.AVISO_WHATSAPP_TELEFONO and settings.AVISO_WHATSAPP_APIKEY)
    )


def _enviar(pedido_id):
    from .models import Pedido

    try:
        pedido = Pedido.objects.select_related("usuario", "metodo_pago", "estado").get(pk=pedido_id)
        asunto, texto, html = armar_mensaje(pedido)
    except Exception:
        logger.exception("No se pudo armar el aviso del pedido #%s", pedido_id)
        return
    for canal, enviar in (
        ("email", lambda: enviar_email(asunto, texto, html)),
        ("WhatsApp", lambda: enviar_whatsapp(texto)),
    ):
        try:
            if enviar():
                logger.info("Aviso del pedido #%s enviado por %s", pedido_id, canal)
        except Exception as e:
            logger.warning("No se pudo avisar el pedido #%s por %s: %s", pedido_id, canal, e)


def _en_segundo_plano(pedido_id):
    if not getattr(settings, "AVISOS_EN_SEGUNDO_PLANO", True):
        _enviar(pedido_id)
        return

    def tarea():
        from django.db import connection

        try:
            _enviar(pedido_id)
        finally:
            connection.close()

    threading.Thread(target=tarea, daemon=True).start()


def avisar_venta(pedido_id):
    """Avisa al vendedor del pedido, una vez que la transacción se guardó."""
    if not configurado():
        return
    transaction.on_commit(lambda: _en_segundo_plano(pedido_id))
