from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Min, Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Categoria, Favorito, Producto, ProductoVariante, ordenar_fotos, ordenar_talles


def _to_decimal(value, default=None):
    if value in (None, ""):
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


ORDENES = {
    "relevancia": ("Más vendidos", ["-destacado", "-compras", "-clics", "nombre"]),
    "nuevos": ("Más nuevos", ["-fecha_alta", "-id"]),
    "precio_asc": ("Menor precio", ["precio_min", "nombre"]),
    "precio_desc": ("Mayor precio", ["-precio_min", "nombre"]),
    "nombre": ("Nombre (A-Z)", ["nombre"]),
}


def product_list(request):
    q = (request.GET.get("q") or "").strip()
    pmin = _to_decimal(request.GET.get("pmin"))
    pmax = _to_decimal(request.GET.get("pmax"))
    orden = request.GET.get("orden") if request.GET.get("orden") in ORDENES else "relevancia"

    selected_cats = [c for c in request.GET.getlist("category") if c.isdigit()]
    selected_colors = request.GET.getlist("color")
    selected_sizes = request.GET.getlist("size")

    qs = (
        Producto.objects.filter(visible=True)
        .select_related("categoria")
        .prefetch_related(Prefetch("variantes", queryset=ProductoVariante.objects.all()))
    )

    if q:
        qs = qs.filter(Q(nombre__icontains=q) | Q(descripcion__icontains=q) | Q(categoria__nombre__icontains=q))
    if pmin is not None:
        qs = qs.filter(variantes__precio_venta__gte=pmin)
    if pmax is not None:
        qs = qs.filter(variantes__precio_venta__lte=pmax)
    if selected_cats:
        qs = qs.filter(Q(categoria_id__in=selected_cats) | Q(categoria__categoria_padre_id__in=selected_cats))
    if selected_colors:
        qs = qs.filter(variantes__color__in=selected_colors)
    if selected_sizes:
        qs = qs.filter(variantes__talle__in=selected_sizes)

    qs = qs.distinct().annotate(precio_min=Min("variantes__precio_venta")).order_by(*ORDENES[orden][1])

    paginator = Paginator(qs, 12)
    products = paginator.get_page(request.GET.get("page"))

    categories = list(
        Categoria.objects.annotate(cantidad=Count("productos", filter=Q(productos__visible=True), distinct=True))
    )
    colors = list(
        ProductoVariante.objects.filter(producto__visible=True)
        .values_list("color", flat=True)
        .distinct()
        .order_by("color")
    )
    sizes = ordenar_talles(
        ProductoVariante.objects.filter(producto__visible=True)
        .order_by("talle")
        .values_list("talle", flat=True)
        .distinct()
    )

    # Chips de "filtros activos" con el link para sacar cada uno
    activos = []

    def sin(param, valor=None):
        params = request.GET.copy()
        if valor is None:
            params.pop(param, None)
        else:
            params.setlist(param, [v for v in params.getlist(param) if v != valor])
        params.pop("page", None)
        return "?" + params.urlencode()

    nombres_cat = {str(c.id): c.nombre for c in categories}
    for c in selected_cats:
        activos.append((nombres_cat.get(c, c), sin("category", c)))
    for c in selected_colors:
        activos.append((c, sin("color", c)))
    for t in selected_sizes:
        activos.append((f"Talle {t}", sin("size", t)))
    if q:
        activos.append((f"“{q}”", sin("q")))
    if pmin is not None or pmax is not None:
        params = request.GET.copy()
        params.pop("pmin", None)
        params.pop("pmax", None)
        activos.append(("Precio", "?" + params.urlencode()))

    titulo = "Todos los productos"
    if len(selected_cats) == 1:
        titulo = nombres_cat.get(selected_cats[0], titulo)
    elif q:
        titulo = "Resultados"

    ctx = {
        "products": products,
        "titulo": titulo,
        "q": q,
        "pmin": "" if pmin is None else str(pmin.normalize()),
        "pmax": "" if pmax is None else str(pmax.normalize()),
        "categories": categories,
        "colors": colors,
        "sizes": sizes,
        "selected_cats": set(selected_cats),
        "selected_colors": set(selected_colors),
        "selected_sizes": set(selected_sizes),
        "orden": orden,
        "ordenes": [(k, v[0]) for k, v in ORDENES.items()],
        "activos": activos,
    }
    return render(request, "catalog/product_list.html", ctx)


def product_detail(request, pk):
    producto = get_object_or_404(
        Producto.objects.select_related("categoria").prefetch_related("variantes", "imagenes"),
        pk=pk,
    )
    if not producto.visible and not request.user.is_staff:
        raise Http404("Producto no disponible")

    Producto.objects.filter(pk=producto.pk).update(clics=F("clics") + 1)
    variantes = list(producto.variantes.all())

    # Imágenes agrupadas por color (las "generales" se muestran con cualquier color)
    generales, por_color = [], {}
    for img in ordenar_fotos(producto.imagenes.all(), producto):
        if img.color:
            por_color.setdefault(img.color, []).append(img.imagen.url)
        else:
            generales.append(img.imagen.url)

    colores = producto.colores
    color_inicial = colores[0] if colores else ""
    if producto.color_predeterminado and producto.color_predeterminado.nombre in colores:
        color_inicial = producto.color_predeterminado.nombre

    datos_variantes = [
        {"id": v.id, "talle": v.talle, "color": v.color, "stock": v.stock, "precio": int(v.precio_venta)}
        for v in variantes
    ]
    precios = [v.precio_venta for v in variantes]

    relacionados = (
        Producto.objects.filter(categoria=producto.categoria, visible=True)
        .exclude(pk=producto.pk)
        .select_related("categoria")
        .prefetch_related("variantes")[:4]
    )

    ctx = {
        "producto": producto,
        "variantes": variantes,
        "colores": colores,
        "talles": producto.talles,
        "color_inicial": color_inicial,
        "foto_principal": producto.imagen.url if producto.imagen else "",
        "fotos_por_color": por_color,
        "fotos_generales": generales,
        "portadas_color": {c: (por_color.get(c) or [None])[0] for c in colores},
        "datos_variantes": datos_variantes,
        "precio_min": min(precios) if precios else None,
        "precio_max": max(precios) if precios else None,
        "relacionados": relacionados,
        "es_favorito": request.user.is_authenticated
        and Favorito.objects.filter(usuario=request.user, producto=producto).exists(),
    }
    return render(request, "catalog/product_detail.html", ctx)


@login_required
@require_POST
def toggle_favorito(request, pk):
    """Agrega o quita un producto de la lista de favoritos"""
    producto = get_object_or_404(Producto, pk=pk)
    favorito, creado = Favorito.objects.get_or_create(usuario=request.user, producto=producto)

    if not creado:
        favorito.delete()
        Producto.objects.filter(pk=pk, favoritos__gt=0).update(favoritos=F("favoritos") - 1)
        messages.info(request, f"Sacaste {producto.nombre} de tus favoritos.")
    else:
        Producto.objects.filter(pk=pk).update(favoritos=F("favoritos") + 1)
        messages.success(request, f"Guardaste {producto.nombre} en tus favoritos.")

    volver = request.META.get("HTTP_REFERER", "/")
    if not url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()}):
        volver = "/"
    return redirect(volver)


@login_required
def favoritos_view(request):
    """Productos que el usuario guardó como favoritos (sección de Mi cuenta)."""
    favoritos = (
        Favorito.objects.filter(usuario=request.user)
        .select_related("producto__categoria")
        .prefetch_related("producto__variantes")
        .order_by("-fecha_agregado")
    )
    productos = [f.producto for f in favoritos]
    from apps.orders.models import Pedido

    return render(
        request,
        "accounts/favoritos.html",
        {
            "productos": productos,
            "seccion": "favoritos",
            "cant_pedidos": Pedido.objects.filter(usuario=request.user).count(),
        },
    )
