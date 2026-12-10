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

from aplications.catalog.models import Producto, ProductoVariante
from aplications.orders.services import calcular_descuento
from aplications.payments import servicio_mp
from aplications.payments.models import MetodoPago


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


def cart_view(request):
    cart = _get_cart(request)
    variantes = ProductoVariante.objects.select_related("producto").in_bulk(
        [int(k) for k in cart if str(k).isdigit()]
    )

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
        items.append({
            "id": key,
            "variante": variante,
            "producto": variante.producto,
            "name": item.get("name") or str(variante),
            "price": price,
            "qty": qty,
            "subtotal": subtotal,
            "image": item.get("image"),
            "stock": variante.stock,
            "sin_stock": qty > variante.stock,
        })

    if cambiado:
        _save_cart(request, cart)
    descuento = calcular_descuento(total, MetodoPago.TRANSFERENCIA)
    return render(request, "cart/cart.html", {
        "cart": items,
        "total": total,
        "descuento": descuento,
        "total_transferencia": total - descuento,
        "unidades": sum(i["qty"] for i in items),
        "mp_disponible": servicio_mp.esta_configurado(),
        "hay_problemas_stock": any(i["sin_stock"] for i in items),
    })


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
            if disponible else "No hay más stock disponible de este producto."
        )
        if _es_ajax(request):
            return JsonResponse({"success": False, "error": mensaje, "total_items": _total_items(cart)})
        messages.error(request, mensaje)
        return redirect("cart:view")

    if key in cart:
        cart[key]["qty"] = qty_actual + sumar
    else:
        cart[key] = {
            "name": f"{variante.producto.nombre} ({variante.talle}, {variante.color})",
            "price": str(variante.precio_venta),
            "qty": sumar,
            "image": variante.producto.imagen.url if variante.producto.imagen else None,
        }
        Producto.objects.filter(pk=variante.producto_id).update(
            agregados_carrito=F("agregados_carrito") + 1
        )
    _save_cart(request, cart)

    if _es_ajax(request):
        return JsonResponse({"success": True, "total_items": _total_items(cart)})
    return redirect("cart:view")


@require_POST
def remove_from_cart(request, variante_id):
    cart = _get_cart(request)
    if cart.pop(str(variante_id), None) is not None:
        _save_cart(request, cart)
    return redirect("cart:view")


@require_POST
def clear_cart(request):
    _save_cart(request, {})
    return redirect("cart:view")


@require_POST
def increase_qty(request, variante_id):
    cart = _get_cart(request)
    key = str(variante_id)
    if key in cart:
        variante = get_object_or_404(ProductoVariante, pk=variante_id)
        if int(cart[key]["qty"]) + 1 > variante.stock:
            messages.error(request, "No hay más stock disponible de este producto.")
        else:
            cart[key]["qty"] = int(cart[key]["qty"]) + 1
            _save_cart(request, cart)
    return redirect("cart:view")


@require_POST
def decrease_qty(request, variante_id):
    cart = _get_cart(request)
    key = str(variante_id)
    if key in cart:
        cart[key]["qty"] = int(cart[key]["qty"]) - 1
        if cart[key]["qty"] <= 0:
            del cart[key]
        _save_cart(request, cart)
    return redirect("cart:view")


# Alias usado por la plantilla del carrito.
remove_one = decrease_qty


def cart_count(request):
    return JsonResponse({"total_items": _total_items(_get_cart(request))})
