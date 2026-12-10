import logging

from django.conf import settings
from django.db import DatabaseError

logger = logging.getLogger(__name__)


def carousel_slides(request):
    """Slides activos del inicio (no rompe el sitio si falla la base)."""
    from .models import CarouselSlide

    try:
        slides = list(CarouselSlide.objects.filter(is_active=True).order_by("order")[:10])
    except DatabaseError:
        logger.exception("No se pudo leer el carrusel")
        slides = []
    return {"carousel_slides": slides}


def layout_meta(request):
    """Categorías para el menú, cantidad de productos en el carrito y colores."""
    from aplications.catalog.models import Categoria, Color, Favorito

    try:
        cats = list(Categoria.objects.filter(categoria_padre__isnull=True))
        colores = {c.nombre.strip().lower(): (c.codigo_hex or "#888888") for c in Color.objects.all()}
        favoritos_ids = set()
        if request.user.is_authenticated:
            favoritos_ids = set(
                Favorito.objects.filter(usuario=request.user).values_list("producto_id", flat=True)
            )
    except DatabaseError:
        logger.exception("No se pudieron leer los datos del menú")
        cats, colores, favoritos_ids = [], {}, set()

    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        cart = {}
    cart_count = sum(int(item.get("qty", 1)) for item in cart.values())
    return {
        "nav_categories": cats,
        "cart_count": cart_count,
        "colores_hex": colores,
        "favoritos_ids": favoritos_ids,
    }


def tienda(request):
    return {
        "tienda": settings.TIENDA,
        "descuento_transferencia": settings.DESCUENTO_TRANSFERENCIA,
    }
