"""
Carrito guardado en la sesión: {"<variante_id>": {"name", "price", "qty", "image"}}.

Los precios y el stock se leen siempre de la base de datos; lo que hay en la
sesión es sólo una referencia para mostrar.
"""

from decimal import Decimal

from django.contrib import messages
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.catalog.models import Producto, ProductoImagen, ProductoVariante
from apps.orders.services import calcular_descuento
from apps.payments import servicio_mp
from apps.payments.models import MetodoPago


def _get_cart(request):
    cart = request.session.get("cart", {})
    return cart if isinstance(cart, dict) else {}


def _save_cart(request, cart):
    request.session["cart"] = cart
    request.session.modified = True


def _total_items(cart):
    return sum(int(item.get("qty", 0)) for item in cart.values())


def _es_ajax(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or request.headers.get("Accept") == "application/json"
    )


def _fotos_por_color(variantes):
    """{(producto_id, color en minúsculas): url} con la primera foto de cada color ("" = foto general)."""
    fotos = {}
    imagenes = ProductoImagen.objects.filter(producto_id__in={v.producto_id for v in variantes}).select_related(
        "producto"
    )
    # La principal primero, después en el orden elegido en el panel
    imagenes = sorted(
        imagenes, key=lambda i: (i.imagen.name != (i.producto.imagen.name if i.producto.imagen else ""), i.orden, i.pk)
    )
    for img in imagenes:
        if img.imagen:
            fotos.setdefault((img.producto_id, (img.color or "").strip().lower()), img.imagen.url)
    return fotos


def _imagen_variante(variante, fotos):
    """La foto del color elegido; si no hay, la principal del producto o una general."""
    return (
        fotos.get((variante.producto_id, variante.color.strip().lower()))
        or (variante.producto.imagen.url if variante.producto.imagen else None)
        or fotos.get((variante.producto_id, ""))
    )


def _contexto_carrito(request):
    cart = _get_cart(request)
    variantes = ProductoVariante.objects.select_related("producto").in_bulk([int(k) for k in cart if str(k).isdigit()])
    fotos = _fotos_por_color(variantes.values())

    items, total, cambiado = [], Decimal("0"), False
    for key, item in list(cart.items()):
        variante = variantes.get(int(key)) if str(key).isdigit() else None
        if variante is None:  # el producto se borró del catálogo
            del cart[key]
            cambiado = True
            continue
        qty = int(item.get("qty", 1))
        price = variante.precio_venta
        subtotal = price * qty
        total += subtotal
        items.append(
            {
                "id": key,
                "variante": variante,
                "producto": variante.producto,
                "name": item.get("name") or str(variante),
                "price": price,
                "qty": qty,
                "subtotal": subtotal,
                "image": _imagen_variante(variante, fotos),
                "stock": variante.stock,
                "sin_stock": qty > variante.stock,
            }
        )

    if cambiado:
        _save_cart(request, cart)
    descuento = calcular_descuento(total, MetodoPago.TRANSFERENCIA)
    return {
        "cart": items,
        "total": total,
        "descuento": descuento,
        "total_transferencia": total - descuento,
        "unidades": sum(i["qty"] for i in items),
        "mp_disponible": servicio_mp.esta_configurado(),
        "hay_problemas_stock": any(i["sin_stock"] for i in items),
    }


def cart_view(request):
    return render(request, "cart/cart.html", _contexto_carrito(request))


def cart_drawer(request):
    """Contenido del carrito desplegable (panel lateral derecho)."""
    return render(request, "cart/_drawer.html", _contexto_carrito(request))


def _responder(request, error=None):
    """Respuesta de las acciones del carrito: JSON si viene del panel lateral, si no redirección."""
    if _es_ajax(request):
        return JsonResponse(
            {
                "success": error is None,
                "error": error,
                "total_items": _total_items(_get_cart(request)),
            }
        )
    if error:
        messages.error(request, error)
    return redirect("cart:view")


@require_POST
def add_to_cart(request, variante_id):
    variante = get_object_or_404(ProductoVariante.objects.select_related("producto"), pk=variante_id)
    cart = _get_cart(request)
    key = str(variante_id)
    qty_actual = int(cart.get(key, {}).get("qty", 0))
    try:
        sumar = max(1, min(int(request.POST.get("qty", 1)), 99))
    except (TypeError, ValueError):
        sumar = 1

    if qty_actual + sumar > variante.stock:
        disponible = max(variante.stock - qty_actual, 0)
        mensaje = (
            f"Sólo quedan {disponible} unidades disponibles de este talle."
            if disponible
            else "No hay más stock disponible de este producto."
        )
        return _responder(request, mensaje)

    if key in cart:
        cart[key]["qty"] = qty_actual + sumar
    else:
        cart[key] = {
            "name": f"{variante.producto.nombre} ({variante.talle}, {variante.color})",
            "price": str(variante.precio_venta),
            "qty": sumar,
            "image": variante.producto.imagen.url if variante.producto.imagen else None,
        }
        Producto.objects.filter(pk=variante.producto_id).update(agregados_carrito=F("agregados_carrito") + 1)
    _save_cart(request, cart)
    return _responder(request)


@require_POST
def remove_from_cart(request, variante_id):
    cart = _get_cart(request)
    if cart.pop(str(variante_id), None) is not None:
        _save_cart(request, cart)
    return _responder(request)


@require_POST
def clear_cart(request):
    _save_cart(request, {})
    return _responder(request)


@require_POST
def increase_qty(request, variante_id):
    cart = _get_cart(request)
    key = str(variante_id)
    if key in cart:
        variante = get_object_or_404(ProductoVariante, pk=variante_id)
        if int(cart[key]["qty"]) + 1 > variante.stock:
            return _responder(request, "No hay más stock disponible de este producto.")
        cart[key]["qty"] = int(cart[key]["qty"]) + 1
        _save_cart(request, cart)
    return _responder(request)


@require_POST
def decrease_qty(request, variante_id):
    cart = _get_cart(request)
    key = str(variante_id)
    if key in cart:
        cart[key]["qty"] = int(cart[key]["qty"]) - 1
        if cart[key]["qty"] <= 0:
            del cart[key]
        _save_cart(request, cart)
    return _responder(request)


# Alias usado por la plantilla del carrito.
remove_one = decrease_qty


def cart_count(request):
    return JsonResponse({"total_items": _total_items(_get_cart(request))})
