from django.contrib.auth.models import User
from django.db.models import Count, F, Prefetch, Q
from django.shortcuts import render

from apps.catalog.models import Categoria, Producto, ProductoVariante


def productos_visibles():
    """Productos publicados, con categoría y variantes precargadas (para las tarjetas)."""
    return (
        Producto.objects.filter(visible=True)
        .select_related("categoria")
        .prefetch_related(Prefetch("variantes", queryset=ProductoVariante.objects.all()))
    )


def home(request):
    """
    Inicio: portada (primer slide activo), categorías, productos destacados
    (primero los marcados como "destacado" y después por popularidad).
    """
    featured = list(
        productos_visibles()
        .annotate(score=F("clics") + F("agregados_carrito") * 2 + F("compras") * 3 + F("favoritos") * 2)
        .order_by("-destacado", "-score", "nombre")[:8]
    )

    categorias = []
    for cat in (
        Categoria.objects.filter(categoria_padre__isnull=True)
        .annotate(cantidad=Count("productos", filter=Q(productos__visible=True)))
        .filter(cantidad__gt=0)[:4]
    ):
        portada = (
            Producto.objects.filter(categoria=cat, visible=True)
            .exclude(imagen="")
            .exclude(imagen__isnull=True)
            .order_by("-destacado", "-compras")
            .first()
        )
        categorias.append({"cat": cat, "cantidad": cat.cantidad, "portada": portada})

    context = {
        "featured": featured,
        "categorias": categorias,
        "producto_portada": featured[0] if featured else None,
        "total_productos": Producto.objects.filter(visible=True).count(),
    }
    return render(request, "core/home.html", context)


def nosotros(request):
    context = {
        "total_productos": Producto.objects.filter(visible=True).count(),
        "total_clientes": User.objects.filter(is_staff=False).count(),
        "fotos": list(productos_visibles().exclude(imagen="").order_by("-destacado", "-compras")[:5]),
    }
    return render(request, "core/nosotros.html", context)


def preguntas_frecuentes(request):
    return render(request, "core/preguntas_frecuentes.html")


def envios_devoluciones(request):
    return render(request, "core/envios_devoluciones.html")


def politica_privacidad(request):
    return render(request, "core/politica_privacidad.html")


def terminos_condiciones(request):
    return render(request, "core/terminos_condiciones.html")
