from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def ars(valor):
    """Formatea un importe como precio argentino: 32000 -> $32.000"""
    if valor in (None, ""):
        return ""
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return valor
    entero = int(numero.quantize(Decimal("1")))
    texto = f"{abs(entero):,}".replace(",", ".")
    return f"-${texto}" if entero < 0 else f"${texto}"


@register.filter
def hex_de(nombre_color, colores):
    """Devuelve el código HEX de un color por su nombre (gris si no está cargado)."""
    if not colores:
        return "#888888"
    return colores.get(str(nombre_color).strip().lower(), "#888888")


@register.filter
def iniciales(user):
    nombre = (user.first_name or user.username or "?")[:1]
    apellido = (user.last_name or "")[:1]
    return (nombre + apellido).upper()


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.simple_tag(takes_context=True)
def url_con(context, **kwargs):
    """Devuelve la query string actual cambiando/agregando parámetros (para paginar y ordenar)."""
    request = context["request"]
    params = request.GET.copy()
    for k, v in kwargs.items():
        if v in (None, ""):
            params.pop(k, None)
        else:
            params[k] = v
    return "?" + params.urlencode() if params else "?"
