from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.paginator import Paginator
from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.shortcuts import render
from django.utils import timezone

from aplications.catalog.models import ProductoVariante
from aplications.orders.models import Pedido, PedidoDetalle, PedidoEstado

from aplications.panel.views import _contadores, staff_requerido

from .utils.pdf_report import generate_sales_pdf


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


def _ganancia(pedidos):
    """Ganancia real: (precio de venta - precio de compra) x cantidad vendida."""
    resultado = PedidoDetalle.objects.filter(pedido__in=pedidos).aggregate(
        total=Sum(
            ExpressionWrapper(
                (F("precio_unitario") - F("variante__precio_compra")) * F("cantidad"),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        )
    )
    return resultado["total"] or Decimal("0")


@staff_requerido
def report_dashboard(request):
    start_date, end_date = _rango_fechas(request)

    # 🔹 Consultar pedidos
    pedidos = _pedidos_vendidos(start_date, end_date)
    ventas_total = pedidos.aggregate(total=Sum('total'))['total'] or Decimal('0')
    ganancia_total = _ganancia(pedidos)
    cantidad_pedidos = pedidos.count()

    # 🔹 Productos más vendidos
    detalles = PedidoDetalle.objects.filter(pedido__in=pedidos)
    top_products = (
        detalles.values('variante')
        .annotate(cantidad=Sum('cantidad'))
        .order_by('-cantidad')
    )

    productos_con_info = []
    for item in top_products:
        try:
            variante = ProductoVariante.objects.select_related('producto').get(pk=item['variante'])
            productos_con_info.append({
                'producto': variante.producto,
                'cantidad': item['cantidad']
            })
        except ProductoVariante.DoesNotExist:
            pass

    paginator = Paginator(productos_con_info, 10)
    page_number = request.GET.get('page')
    top_products_page = paginator.get_page(page_number)

    # 🔹 Ventas por semana
    weeks = []
    current = start_date
    while current < end_date:
        week_end = current + timedelta(days=6)
        week_sales = pedidos.filter(fecha__gte=current, fecha__lt=min(week_end + timedelta(days=1), end_date)).aggregate(total=Sum('total'))['total'] or Decimal('0')
        weeks.append({
            'start': timezone.localtime(current).date(),
            'end': timezone.localtime(min(week_end, end_date - timedelta(days=1))).date(),
            'total': week_sales
        })
        current = week_end + timedelta(days=1)

    # 🔹 Contexto para template
    context = {
        'ventas_total': ventas_total,
        'ganancia_total': ganancia_total,
        'cantidad_pedidos': cantidad_pedidos,
        'top_products_page': top_products_page,
        'weeks': weeks,
        'start': timezone.localtime(start_date).date(),
        'end': timezone.localtime(end_date - timedelta(days=1)).date(),
    }

    context.update(_contadores())
    context["seccion"] = "reportes"
    return render(request, "panel/reportes.html", context)


@staff_requerido
def export_pdf(request):
    start_date, end_date = _rango_fechas(request)
    pedidos = _pedidos_vendidos(start_date, end_date)
    ventas_total = pedidos.aggregate(total=Sum("total"))["total"] or Decimal("0")
    ganancia_total = _ganancia(pedidos)

    return generate_sales_pdf(
        ventas_total=round(ventas_total, 2),
        cantidad_pedidos=pedidos.count(),
        ganancia_total=round(ganancia_total, 2),
    )
