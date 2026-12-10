from django.db.models import F
from django.shortcuts import render

from aplications.catalog.models import Producto


def home(request):
    """
    Página principal: muestra los productos destacados según su popularidad
    (clics, favoritos, compras y veces agregados al carrito).
    """
    featured = Producto.objects.annotate(
        score=F("clics") + F("agregados_carrito") * 2 + F("compras") * 3 + F("favoritos") * 2
    ).order_by("-score")[:12]
    return render(request, "core/home.html", {"featured": featured})


def preguntas_frecuentes(request):
    return render(request, "core/preguntas_frecuentes.html")


def envios_devoluciones(request):
    return render(request, "core/envios_devoluciones.html")


def politica_privacidad(request):
    return render(request, "core/politica_privacidad.html")


def terminos_condiciones(request):
    return render(request, "core/terminos_condiciones.html")
