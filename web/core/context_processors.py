import logging

from django.db import DatabaseError

logger = logging.getLogger(__name__)


def carousel_slides(request):
    """Slides activos del carrusel de la home (no rompe el sitio si falla la base)."""
    from .models import CarouselSlide

    try:
        slides = list(CarouselSlide.objects.filter(is_active=True).order_by("order")[:10])
    except DatabaseError:
        logger.exception("No se pudo leer el carrusel")
        slides = []
    return {"carousel_slides": slides}


def layout_meta(request):
    """Categorías para la barra de navegación y cantidad de productos en el carrito."""
    from aplications.catalog.models import Categoria

    try:
        cats = list(Categoria.objects.filter(categoria_padre__isnull=True))
    except DatabaseError:
        logger.exception("No se pudieron leer las categorías")
        cats = []

    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        cart = {}
    cart_count = sum(int(item.get("qty", 1)) for item in cart.values())
    return {"nav_categories": cats, "cart_count": cart_count}
