from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.shortcuts import render
from django.utils import timezone

from apps.catalog.models import Producto, ProductoVariante
from apps.orders.models import Pedido, PedidoDetalle, PedidoEstado
from apps.panel.views import STOCK_BAJO, _contadores, staff_requerido

from .utils.pdf_report import generate_sales_pdf

_DINERO = DecimalField(max_digits=14, decimal_places=2)


def _rango_fechas(request):
    """
    Devuelve (inicio, fin) como datetimes con zona horaria. `fin` es exclusivo.
    Sin fechas válidas usa el mes actual.
    """
    hoy = timezone.localdate()
    try:
        inicio = datetime.strptime(request.GET.get("start", ""), "%Y-%m-%d").date()
        fin = datetime.strptime(request.GET.get("end", ""), "%Y-%m-%d").date()
    except ValueError:
        inicio, fin = hoy.replace(day=1), hoy
    if fin < inicio:
        inicio, fin = fin, inicio
    tz = timezone.get_current_timezone()
    return (
        timezone.make_aware(datetime.combine(inicio, time.min), tz),
        timezone.make_aware(datetime.combine(fin + timedelta(days=1), time.min), tz),
    )


def _pedidos_vendidos(start_date, end_date):
    """Pedidos del período que efectivamente se pagaron (sin pendientes ni cancelados)."""
    return Pedido.objects.filter(
        fecha__gte=start_date,
        fecha__lt=end_date,
        estado__tipo__in=[PedidoEstado.TIPO_EN_CURSO, PedidoEstado.TIPO_FINALIZADO],
    )


def _ganancia_expr():
    """(precio de venta - precio de compra) x cantidad, por renglón del pedido."""
    return ExpressionWrapper(
        (F("precio_unitario") - F("variante__precio_compra")) * F("cantidad"), output_field=_DINERO
    )


def _datos_reporte(start_date, end_date):
    """Todos los números del reporte; los usa la pantalla y el PDF."""
    pedidos = _pedidos_vendidos(start_date, end_date)
    detalles = PedidoDetalle.objects.filter(pedido__in=pedidos)

    def ingreso():
        return ExpressionWrapper(F("precio_unitario") * F("cantidad"), output_field=_DINERO)

    resumen = pedidos.aggregate(ventas=Sum("total"), descuentos=Sum("descuento"), n=Count("id"))
    ventas_total = resumen["ventas"] or Decimal("0")
    cantidad_pedidos = resumen["n"]
    totales = detalles.aggregate(ganancia=Sum(_ganancia_expr()), unidades=Sum("cantidad"), bruto=Sum(ingreso()))
    # Lo descontado por transferencia también resta de la ganancia
    ganancia_total = (totales["ganancia"] or Decimal("0")) - (resumen["descuentos"] or Decimal("0"))

    top = list(
        detalles.values("variante__producto", "variante__producto__nombre", "variante__producto__categoria__nombre")
        .annotate(uds=Sum("cantidad"), ingresos=Sum(ingreso()), ganancia=Sum(_ganancia_expr()))
        .order_by("-uds", "-ingresos")
    )
    productos = Producto.objects.in_bulk([t["variante__producto"] for t in top])
    top_productos = [
        {
            "producto": productos.get(t["variante__producto"]),
            "nombre": t["variante__producto__nombre"],
            "categoria": t["variante__producto__categoria__nombre"] or "—",
            "cantidad": t["uds"] or 0,
            "ingresos": t["ingresos"] or Decimal("0"),
            "ganancia": t["ganancia"] or Decimal("0"),
        }
        for t in top
    ]

    por_categoria = list(
        detalles.values(categoria=F("variante__producto__categoria__nombre"))
        .annotate(unidades=Sum("cantidad"), ingresos=Sum(ingreso()))
        .order_by("-ingresos")
    )
    por_metodo = list(
        pedidos.values(metodo=F("metodo_pago__nombre")).annotate(n=Count("id"), total=Sum("total")).order_by("-total")
    )

    # Ventas por día (para el gráfico) y por semana
    por_dia = {}
    for fecha, total in pedidos.values_list("fecha", "total"):
        dia = timezone.localtime(fecha).date()
        por_dia[dia] = por_dia.get(dia, Decimal("0")) + total
    dias = []
    d = timezone.localtime(start_date).date()
    ultimo = timezone.localtime(end_date - timedelta(days=1)).date()
    while d <= ultimo:
        dias.append({"fecha": d, "total": por_dia.get(d, Decimal("0"))})
        d += timedelta(days=1)
    weeks = []
    for i in range(0, len(dias), 7):
        bloque = dias[i : i + 7]
        weeks.append(
            {"start": bloque[0]["fecha"], "end": bloque[-1]["fecha"], "total": sum(x["total"] for x in bloque)}
        )

    lista_pedidos = list(pedidos.select_related("usuario", "estado", "metodo_pago").order_by("fecha"))
    stock_bajo = list(
        ProductoVariante.objects.filter(stock__lte=STOCK_BAJO, producto__visible=True)
        .select_related("producto")
        .order_by("stock", "producto__nombre")[:30]
    )

    return {
        "ventas_total": ventas_total,
        "ganancia_total": ganancia_total,
        "margen": round(ganancia_total / ventas_total * 100) if ventas_total else 0,
        "cantidad_pedidos": cantidad_pedidos,
        "unidades": totales["unidades"] or 0,
        "ticket_promedio": (ventas_total / cantidad_pedidos) if cantidad_pedidos else Decimal("0"),
        "descuentos": resumen["descuentos"] or Decimal("0"),
        "top_productos": top_productos,
        "por_categoria": por_categoria,
        "por_metodo": por_metodo,
        "dias": dias,
        "weeks": weeks,
        "pedidos": lista_pedidos,
        "stock_bajo": stock_bajo,
        "start": timezone.localtime(start_date).date(),
        "end": ultimo,
    }


@staff_requerido
def report_dashboard(request):
    datos = _datos_reporte(*_rango_fechas(request))
    datos["top_products_page"] = Paginator(datos["top_productos"], 10).get_page(request.GET.get("page"))
    datos.update(_contadores())
    datos["seccion"] = "reportes"
    return render(request, "panel/reportes.html", datos)


@staff_requerido
def export_pdf(request):
    return generate_sales_pdf(_datos_reporte(*_rango_fechas(request)))
