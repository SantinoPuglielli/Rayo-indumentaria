"""
Panel de administración de la tienda (para el dueño o los empleados).

Se entra desde el mismo login que los clientes: si el usuario es "staff",
después de iniciar sesión va directo acá. El admin técnico de Django sigue
existiendo en ADMIN_URL para casos especiales.
"""

from datetime import timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Min, Q, Sum
from django.db.models.deletion import ProtectedError
from django.db.models.functions import TruncDate
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.auditoria.models import Auditoria
from apps.catalog.models import (
    Categoria,
    Color,
    Producto,
    ProductoImagen,
    ProductoVariante,
    Talle,
    ordenar_fotos,
    ordenar_talles,
)
from apps.orders import services
from apps.orders.models import Pedido, PedidoDetalle, PedidoEstado
from apps.payments.models import MetodoPago
from core.models import CarouselSlide

STOCK_BAJO = 3
TIPOS_PAGADOS = [PedidoEstado.TIPO_EN_CURSO, PedidoEstado.TIPO_FINALIZADO]


def staff_requerido(vista):
    """Sólo para usuarios administradores. Si no inició sesión, lo manda al login."""

    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('accounts:login')}?next={request.get_full_path()}")
        if not request.user.is_staff:
            messages.error(request, "No tenés permiso para entrar al panel de administración.")
            return redirect("home")
        return vista(request, *args, **kwargs)

    return envoltura


def _registrar(request, accion, tabla, registro_id, detalle):
    Auditoria.objects.create(
        usuario=request.user,
        accion=accion,
        tabla_afectada=tabla,
        registro_id=registro_id,
        detalle=detalle,
        ip=request.META.get("REMOTE_ADDR"),
    )


def _contadores():
    """Números que se muestran en el menú lateral."""
    return {
        "n_pendientes": Pedido.objects.filter(
            estado__nombre=PedidoEstado.PENDIENTE_PAGO,
            metodo_pago__nombre=MetodoPago.TRANSFERENCIA,
        ).count(),
    }


def _render(request, template, context, seccion):
    context.update(_contadores())
    context["seccion"] = seccion
    return render(request, template, context)


# =====================================================================
# Inicio
# =====================================================================
@staff_requerido
def inicio(request):
    hoy = timezone.localdate()
    try:
        dias = max(7, min(int(request.GET.get("dias", 14)), 90))
    except ValueError:
        dias = 14
    desde = hoy - timedelta(days=dias - 1)
    anterior_desde = desde - timedelta(days=dias)

    pagados = Pedido.objects.filter(estado__tipo__in=TIPOS_PAGADOS)
    periodo = pagados.filter(fecha__date__gte=desde)
    anterior = pagados.filter(fecha__date__gte=anterior_desde, fecha__date__lt=desde)

    ventas = periodo.aggregate(t=Sum("total"))["t"] or Decimal("0")
    ventas_ant = anterior.aggregate(t=Sum("total"))["t"] or Decimal("0")
    variacion = round((ventas - ventas_ant) / ventas_ant * 100) if ventas_ant else None
    ganancia = PedidoDetalle.objects.filter(pedido__in=periodo).aggregate(
        g=Sum(
            ExpressionWrapper(
                (F("precio_unitario") - F("variante__precio_compra")) * F("cantidad"),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        )
    )["g"] or Decimal("0")

    # Ventas por día (gráfico de barras)
    por_dia = {
        r["dia"]: r["t"] for r in periodo.annotate(dia=TruncDate("fecha")).values("dia").annotate(t=Sum("total"))
    }
    serie = [(desde + timedelta(days=i), por_dia.get(desde + timedelta(days=i), Decimal("0"))) for i in range(dias)]
    maximo = max([v for _, v in serie] + [Decimal("1")])
    barras = [{"dia": d, "total": v, "alto": max(3, int(v / maximo * 100))} for d, v in serie]
    mejor = max(barras, key=lambda b: b["total"]) if barras else None

    bajo_stock = (
        ProductoVariante.objects.filter(stock__lte=STOCK_BAJO, producto__visible=True)
        .select_related("producto")
        .order_by("stock", "producto__nombre")
    )
    transferencias = Pedido.objects.filter(
        estado__nombre=PedidoEstado.PENDIENTE_PAGO, metodo_pago__nombre=MetodoPago.TRANSFERENCIA
    )
    para_enviar = Pedido.objects.filter(estado__nombre=PedidoEstado.PAGADO)

    top = (
        PedidoDetalle.objects.filter(pedido__in=pagados.filter(fecha__date__gte=hoy.replace(day=1)))
        .values("variante__producto")
        .annotate(u=Sum("cantidad"))
        .order_by("-u")[:4]
    )
    productos_top = Producto.objects.select_related("categoria").in_bulk([t["variante__producto"] for t in top])

    context = {
        "dias": dias,
        "ventas": ventas,
        "variacion": variacion,
        "cant_pagados": periodo.count(),
        "cant_pagados_ant": anterior.count(),
        "ganancia": ganancia,
        "margen": round(ganancia / ventas * 100) if ventas else 0,
        "cant_bajo_stock": bajo_stock.count(),
        "barras": barras,
        "mejor": mejor if mejor and mejor["total"] else None,
        "transferencias": transferencias.count(),
        "para_enviar": para_enviar.count(),
        "bajo_stock": bajo_stock[:3],
        "ultimos": Pedido.objects.select_related("usuario", "estado", "metodo_pago").order_by("-fecha")[:6],
        "top": [
            (productos_top.get(t["variante__producto"]), t["u"])
            for t in top
            if productos_top.get(t["variante__producto"])
        ],
        "saludo": "Buen día"
        if timezone.localtime().hour < 13
        else ("Buenas tardes" if timezone.localtime().hour < 20 else "Buenas noches"),
    }
    return _render(request, "panel/inicio.html", context, "inicio")


# =====================================================================
# Pedidos
# =====================================================================
FILTROS_PEDIDOS = [
    ("", "Todos", None),
    ("pendientes", "Pendientes de pago", PedidoEstado.PENDIENTE_PAGO),
    ("pagados", "Pagados", PedidoEstado.PAGADO),
    ("enviados", "Enviados", PedidoEstado.ENVIADO),
    ("entregados", "Entregados", PedidoEstado.ENTREGADO),
    ("cancelados", "Cancelados", PedidoEstado.CANCELADO),
]


@staff_requerido
def pedidos(request):
    filtro = request.GET.get("estado", "")
    pago = request.GET.get("pago", "")
    q = (request.GET.get("q") or "").strip()

    qs = Pedido.objects.select_related("usuario", "estado", "metodo_pago").order_by("-fecha")
    tabs = []
    for clave, label, estado in FILTROS_PEDIDOS:
        n = qs.count() if estado is None else qs.filter(estado__nombre=estado).count()
        tabs.append((clave, label, n))
        if clave == filtro and estado:
            qs = qs.filter(estado__nombre=estado)
    if pago == "mp":
        qs = qs.filter(metodo_pago__nombre=MetodoPago.MERCADO_PAGO)
    elif pago == "tr":
        qs = qs.filter(metodo_pago__nombre=MetodoPago.TRANSFERENCIA)
    if q:
        filtro_q = (
            Q(usuario__first_name__icontains=q)
            | Q(usuario__last_name__icontains=q)
            | Q(usuario__email__icontains=q)
            | Q(numero_seguimiento__icontains=q)
        )
        if q.lstrip("#").isdigit():
            filtro_q |= Q(pk=int(q.lstrip("#")))
        qs = qs.filter(filtro_q)

    pagina = Paginator(qs, 25).get_page(request.GET.get("page"))
    return _render(
        request,
        "panel/pedidos.html",
        {
            "pedidos": pagina,
            "tabs": tabs,
            "filtro": filtro,
            "pago": pago,
            "q": q,
        },
        "pedidos",
    )


@staff_requerido
def pedido(request, pk):
    p = get_object_or_404(Pedido.objects.select_related("usuario", "estado", "metodo_pago"), pk=pk)
    perfil = getattr(p.usuario, "perfil", None)
    return _render(
        request,
        "panel/pedido.html",
        {
            "p": p,
            "perfil": perfil,
            "detalles": p.detalles.select_related("variante__producto"),
            "pagos": p.pagos.select_related("metodo_pago"),
        },
        "pedidos",
    )


ACCIONES_PEDIDO = {
    "confirmar": (PedidoEstado.PAGADO, "Confirmaste el pago del pedido #{pk}."),
    "enviar": (PedidoEstado.ENVIADO, "Marcaste el pedido #{pk} como enviado."),
    "entregar": (PedidoEstado.ENTREGADO, "Marcaste el pedido #{pk} como entregado."),
    "cancelar": (PedidoEstado.CANCELADO, "Cancelaste el pedido #{pk} (el stock se devolvió si correspondía)."),
    "pendiente": (PedidoEstado.PENDIENTE_PAGO, "Volviste el pedido #{pk} a pendiente de pago."),
}


@staff_requerido
@require_POST
def pedido_accion(request, pk):
    accion = request.POST.get("accion")
    p = get_object_or_404(Pedido, pk=pk)
    if accion == "seguimiento":
        p.numero_seguimiento = (request.POST.get("numero_seguimiento") or "").strip()[:60]
        p.save(update_fields=["numero_seguimiento"])
        messages.success(request, f"Guardaste el número de seguimiento del pedido #{pk}.")
    elif accion in ACCIONES_PEDIDO:
        estado, mensaje = ACCIONES_PEDIDO[accion]
        seguimiento = request.POST.get("numero_seguimiento") if accion == "enviar" else None
        anterior = p.estado.nombre
        services.cambiar_estado(pk, estado, numero_seguimiento=seguimiento)
        _registrar(request, "CAMBIO_ESTADO", "Pedido", pk, f"{anterior} → {estado}")
        messages.success(request, mensaje.format(pk=pk))
    else:
        messages.error(request, "Acción no válida.")

    volver = request.POST.get("volver")
    if volver and url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()}):
        return redirect(volver)
    return redirect("panel:pedido", pk=pk)


# =====================================================================
# Productos
# =====================================================================
@staff_requerido
def productos(request):
    filtro = request.GET.get("ver", "")
    cat = request.GET.get("categoria", "")
    q = (request.GET.get("q") or "").strip()
    orden = request.GET.get("orden", "recientes")

    base = Producto.objects.select_related("categoria").prefetch_related("variantes")
    bajo_ids = ProductoVariante.objects.filter(stock__lte=STOCK_BAJO).values("producto_id")
    tabs = [
        ("", "Todos", base.count()),
        ("publicados", "Publicados", base.filter(visible=True).count()),
        ("ocultos", "Ocultos", base.filter(visible=False).count()),
        ("bajo", "Stock bajo", base.filter(pk__in=bajo_ids).count()),
    ]
    qs = base
    if filtro == "publicados":
        qs = qs.filter(visible=True)
    elif filtro == "ocultos":
        qs = qs.filter(visible=False)
    elif filtro == "bajo":
        qs = qs.filter(pk__in=bajo_ids)
    if cat.isdigit():
        qs = qs.filter(categoria_id=cat)
    if q:
        qs = qs.filter(Q(nombre__icontains=q) | Q(categoria__nombre__icontains=q))
    ordenes = {
        "recientes": ["-fecha_alta", "-id"],
        "nombre": ["nombre"],
        "stock": ["stock_t", "nombre"],
        "precio": ["precio_min", "nombre"],
    }
    qs = qs.annotate(stock_t=Sum("variantes__stock"), precio_min=Min("variantes__precio_venta"))
    qs = qs.order_by(*ordenes.get(orden, ordenes["recientes"]))

    pagina = Paginator(qs, 20).get_page(request.GET.get("page"))
    totales = {
        "productos": base.count(),
        "variantes": ProductoVariante.objects.count(),
        "bajo": ProductoVariante.objects.filter(stock__lte=STOCK_BAJO).count(),
    }
    return _render(
        request,
        "panel/productos.html",
        {
            "productos": pagina,
            "tabs": tabs,
            "filtro": filtro,
            "cat": cat,
            "q": q,
            "orden": orden,
            "categorias": Categoria.objects.all(),
            "totales": totales,
            "stock_bajo": STOCK_BAJO,
        },
        "productos",
    )


@staff_requerido
@require_POST
def producto_visible(request, pk):
    p = get_object_or_404(Producto, pk=pk)
    p.visible = not p.visible
    p.save(update_fields=["visible"])
    messages.success(request, f"{p.nombre} ahora está {'visible' if p.visible else 'oculto'} en la tienda.")
    volver = request.POST.get("volver")
    return redirect(volver if volver and volver.startswith("/") else "panel:productos")


@staff_requerido
@require_POST
def producto_eliminar(request, pk):
    p = get_object_or_404(Producto, pk=pk)
    nombre = p.nombre
    try:
        with transaction.atomic():
            p.delete()
    except ProtectedError:
        p.visible = False
        p.save(update_fields=["visible"])
        messages.warning(
            request,
            f"{nombre} tiene pedidos asociados, así que no se puede borrar. Lo ocultamos de la tienda.",
        )
    else:
        _registrar(request, "ELIMINAR", "Producto", pk, nombre)
        messages.success(request, f"Eliminaste {nombre}.")
    return redirect("panel:productos")


def _decimal(valor):
    """Acepta "16500", "16.500", "16500,50" o "16500.50"."""
    texto = str(valor or "").strip().replace("$", "").replace(" ", "")
    if not texto:
        return None
    if "," in texto:  # formato argentino: 16.500,50
        texto = texto.replace(".", "").replace(",", ".")
    elif texto.count(".") == 1 and len(texto.split(".")[1]) <= 2:
        pass  # 16500.50
    else:
        texto = texto.replace(".", "")  # 16.500
    try:
        numero = Decimal(texto)
    except (InvalidOperation, ValueError):
        return None
    return numero if numero >= 0 else None


def _entero(valor, defecto=0):
    try:
        return max(0, int(str(valor).strip()))
    except (TypeError, ValueError):
        return defecto


@staff_requerido
def producto_form(request, pk=None):
    producto = get_object_or_404(Producto, pk=pk) if pk else None
    errores = []

    if request.method == "POST":
        nombre = (request.POST.get("nombre") or "").strip()
        descripcion = (request.POST.get("descripcion") or "").strip()
        categoria_id = request.POST.get("categoria")
        nueva_categoria = (request.POST.get("nueva_categoria") or "").strip()
        talles = [t.strip() for t in request.POST.getlist("talles") if t.strip()]
        colores = [c.strip() for c in request.POST.getlist("colores") if c.strip()]
        talle_nuevo = (request.POST.get("talle_nuevo") or "").strip()[:10]
        color_nuevo = (request.POST.get("color_nuevo") or "").strip()[:50]
        color_nuevo_hex = (request.POST.get("color_nuevo_hex") or "").strip()[:7]

        # Si ya existe con otras mayúsculas ("xs" y "XS"), se usa el que ya está.
        if talle_nuevo:
            existente = Talle.objects.filter(nombre__iexact=talle_nuevo).first()
            talle_nuevo = existente.nombre if existente else Talle.objects.create(nombre=talle_nuevo).nombre
            if talle_nuevo not in talles:
                talles.append(talle_nuevo)
        if color_nuevo:
            existente = Color.objects.filter(nombre__iexact=color_nuevo).first()
            if existente is None:
                existente = Color.objects.create(nombre=color_nuevo, codigo_hex=color_nuevo_hex or None)
            color_nuevo = existente.nombre
            if color_nuevo not in colores:
                colores.append(color_nuevo)

        if not nombre:
            errores.append("Poné un nombre al producto.")
        elif Producto.objects.filter(nombre__iexact=nombre).exclude(pk=pk).exists():
            errores.append("Ya existe otro producto con ese nombre.")
        if nueva_categoria:
            categoria, _ = Categoria.objects.get_or_create(nombre=nueva_categoria)
        else:
            categoria = Categoria.objects.filter(pk=categoria_id).first() if str(categoria_id).isdigit() else None
        if categoria is None:
            errores.append("Elegí una categoría.")
        if not talles:
            errores.append("Elegí al menos un talle.")
        if not colores:
            errores.append("Elegí al menos un color.")

        # Un solo precio para todo el producto; lo que cambia por color y talle es el stock
        precio_venta = _decimal(request.POST.get("precio_venta"))
        precio_compra = _decimal(request.POST.get("precio_compra")) or Decimal("0")
        if not precio_venta:
            errores.append("Poné el precio de venta.")
        filas = [
            (c, t, _entero(request.POST.get(f"stock[{c}|{t}]")), precio_compra, precio_venta)
            for c in colores
            for t in talles
        ]

        if not errores:
            with transaction.atomic():
                creado = producto is None
                if creado:
                    producto = Producto()
                producto.nombre = nombre
                producto.descripcion = descripcion
                producto.categoria = categoria
                producto.visible = bool(request.POST.get("visible"))
                producto.es_nuevo = bool(request.POST.get("es_nuevo"))
                producto.destacado = bool(request.POST.get("destacado"))
                producto.color_predeterminado = Color.objects.filter(nombre=colores[0]).first()
                producto.talle_predeterminado = Talle.objects.filter(nombre=talles[0]).first()
                producto.save()

                # Variantes
                existentes = {(v.color, v.talle): v for v in producto.variantes.all()}
                for c, t, stock, compra, venta in filas:
                    v = existentes.pop((c, t), None) or ProductoVariante(producto=producto, color=c, talle=t)
                    v.stock, v.precio_compra, v.precio_venta = stock, compra, venta
                    v.save()
                for v in existentes.values():  # combinaciones que se destildaron
                    try:
                        with transaction.atomic():
                            v.delete()
                    except ProtectedError:  # ya se vendió: la dejamos sin stock
                        v.stock = 0
                        v.save(update_fields=["stock"])

                # Fotos existentes: color, borrar
                for img in producto.imagenes.all():
                    if request.POST.get(f"borrar_foto_{img.pk}"):
                        img.delete()
                        continue
                    color_foto = request.POST.get(f"color_foto_{img.pk}")
                    if color_foto is not None and color_foto != (img.color or ""):
                        img.color = color_foto or None
                        img.save(update_fields=["color"])
                # Orden de las fotos (el que quedó al arrastrarlas en el panel)
                ids = [int(i) for i in (request.POST.get("orden_fotos") or "").split(",") if i.isdigit()]
                posicion = {pk: n for n, pk in enumerate(ids)}
                for img in producto.imagenes.all():
                    nuevo_orden = posicion.get(img.pk, len(ids) + img.orden)
                    if img.orden != nuevo_orden:
                        img.orden = nuevo_orden
                        img.save(update_fields=["orden"])
                # Fotos nuevas (van al final)
                color_nuevas = request.POST.get("color_fotos_nuevas") or None
                orden = max([i.orden for i in producto.imagenes.all()] or [-1]) + 1
                for archivo in request.FILES.getlist("fotos"):
                    ProductoImagen.objects.create(producto=producto, imagen=archivo, color=color_nuevas, orden=orden)
                    orden += 1
                # Foto principal
                principal = request.POST.get("principal")
                elegida = producto.imagenes.filter(pk=principal).first() if str(principal).isdigit() else None
                if elegida is None and (not producto.imagen or principal == "primera"):
                    elegida = producto.imagenes.order_by("orden", "pk").first()
                if elegida is not None:
                    producto.imagen = elegida.imagen.name
                    producto.save(update_fields=["imagen"])

                _registrar(request, "CREAR" if creado else "EDITAR", "Producto", producto.pk, producto.nombre)
            messages.success(request, f"{'Publicaste' if creado else 'Guardaste'} {producto.nombre}.")
            if request.POST.get("seguir"):
                return redirect("panel:producto_editar", pk=producto.pk)
            return redirect("panel:productos")

    # Datos para el formulario
    variantes, precios = {}, {"compra": "", "venta": ""}
    if producto:
        for v in producto.variantes.all():
            variantes[f"{v.color}|{v.talle}"] = {"stock": v.stock}
        # Si en algún momento hubo precios distintos, se toma el más alto
        ultima = producto.variantes.order_by("-precio_venta").first()
        if ultima:
            precios = {"compra": int(ultima.precio_compra), "venta": int(ultima.precio_venta)}
    if request.method == "POST":  # si hubo errores, respetamos lo que eligió
        sel_talles = request.POST.getlist("talles")
        sel_colores = request.POST.getlist("colores")
        precios = {"compra": request.POST.get("precio_compra", ""), "venta": request.POST.get("precio_venta", "")}
        for clave in request.POST:
            if clave.startswith("stock["):
                variantes.setdefault(clave[6:].rstrip("]"), {})["stock"] = request.POST[clave]
    elif producto:
        sel_talles, sel_colores = producto.talles, producto.colores
    else:
        sel_talles, sel_colores = [], []

    todos_talles = ordenar_talles(set(Talle.objects.values_list("nombre", flat=True)) | set(sel_talles))
    colores_db = {c.nombre: c.codigo_hex or "#888888" for c in Color.objects.all()}
    for c in sel_colores:
        colores_db.setdefault(c, "#888888")

    return _render(
        request,
        "panel/producto_form.html",
        {
            "producto": producto,
            "errores": errores,
            "datos": request.POST if request.method == "POST" else None,
            "categorias": Categoria.objects.all(),
            "todos_talles": todos_talles,
            "colores_db": colores_db,
            "sel_talles": sel_talles,
            "sel_colores": sel_colores,
            "variantes": variantes,
            "precios": precios,
            "imagenes": ordenar_fotos(producto.imagenes.all(), producto) if producto else [],
            "talles_en_uso": set(ProductoVariante.objects.values_list("talle", flat=True)),
            "colores_en_uso": set(ProductoVariante.objects.values_list("color", flat=True)),
        },
        "productos",
    )


@staff_requerido
@require_POST
def opcion_eliminar(request):
    """Borra un talle o un color de la lista de opciones, si ningún producto lo usa."""
    tipo = request.POST.get("tipo")
    nombre = (request.POST.get("nombre") or "").strip()
    modelo, campo = {"talle": (Talle, "talle"), "color": (Color, "color")}.get(tipo, (None, None))
    if modelo is None or not nombre:
        return JsonResponse({"ok": False, "error": "Opción inválida."}, status=400)
    productos = list(
        Producto.objects.filter(**{f"variantes__{campo}": nombre}).distinct().values_list("nombre", flat=True)[:5]
    )
    if productos:
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    f"No se puede borrar «{nombre}» porque lo usa{'n' if len(productos) > 1 else ''}: "
                    f"{', '.join(productos)}. Sacalo de {'esos productos' if len(productos) > 1 else 'ese producto'} primero."
                ),
            }
        )
    modelo.objects.filter(nombre=nombre).delete()
    _registrar(request, "ELIMINAR", tipo.capitalize(), None, nombre)
    return JsonResponse({"ok": True})


# =====================================================================
# Categorías, clientes, registros, portada
# =====================================================================
@staff_requerido
def categorias(request):
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "crear":
            nombre = (request.POST.get("nombre") or "").strip()
            padre = request.POST.get("padre")
            if nombre:
                Categoria.objects.get_or_create(
                    nombre=nombre,
                    defaults={"categoria_padre_id": int(padre) if str(padre).isdigit() else None},
                )
                messages.success(request, f"Creaste la categoría {nombre}.")
        elif accion == "renombrar":
            c = get_object_or_404(Categoria, pk=request.POST.get("id"))
            nombre = (request.POST.get("nombre") or "").strip()
            if nombre and not Categoria.objects.filter(nombre__iexact=nombre).exclude(pk=c.pk).exists():
                c.nombre = nombre
                c.save(update_fields=["nombre"])
                messages.success(request, "Guardaste el nombre de la categoría.")
            else:
                messages.error(request, "Ese nombre está vacío o ya existe.")
        elif accion == "eliminar":
            c = get_object_or_404(Categoria, pk=request.POST.get("id"))
            try:
                c.delete()
                messages.success(request, f"Eliminaste la categoría {c.nombre}.")
            except ProtectedError:
                messages.error(request, "No se puede eliminar: tiene productos. Movelos a otra categoría primero.")
        return redirect("panel:categorias")

    cats = Categoria.objects.select_related("categoria_padre").annotate(n=Count("productos"))
    return _render(request, "panel/categorias.html", {"cats": cats}, "categorias")


@staff_requerido
def clientes(request):
    q = (request.GET.get("q") or "").strip()
    qs = User.objects.filter(is_staff=False).select_related("perfil")
    if q:
        qs = qs.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q))
    qs = qs.annotate(
        n_pedidos=Count("pedidos", distinct=True),
        total=Sum("pedidos__total", filter=Q(pedidos__estado__tipo__in=TIPOS_PAGADOS)),
    ).order_by("-date_joined")
    return _render(
        request,
        "panel/clientes.html",
        {
            "clientes": Paginator(qs, 30).get_page(request.GET.get("page")),
            "q": q,
        },
        "clientes",
    )


@staff_requerido
def registros(request):
    qs = Auditoria.objects.select_related("usuario").all()
    return _render(
        request,
        "panel/registros.html",
        {
            "registros": Paginator(qs, 40).get_page(request.GET.get("page")),
        },
        "registros",
    )


@staff_requerido
def portada(request):
    slide = CarouselSlide.objects.filter(is_active=True).order_by("order").first() or CarouselSlide(order=0)
    if request.method == "POST":
        slide.title = (request.POST.get("title") or "").strip()[:120]
        slide.subtitle = (request.POST.get("subtitle") or "").strip()[:200]
        slide.button_text = (request.POST.get("button_text") or "").strip()[:50]
        url = (request.POST.get("button_url") or "").strip()[:300]
        slide.button_url = url if url.startswith(("/", "http://", "https://")) else "/catalog/"
        slide.is_active = True
        if request.FILES.get("image"):
            slide.image = request.FILES["image"]
        if not slide.image:
            messages.error(request, "Subí una foto para la portada.")
        else:
            slide.save()
            messages.success(request, "Guardaste la portada del inicio.")
            return redirect("panel:portada")
    return _render(request, "panel/portada.html", {"slide": slide, "admin_url": settings.ADMIN_URL}, "portada")
