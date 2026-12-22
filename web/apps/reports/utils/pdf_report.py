"""
Reporte de ventas en PDF con la estética de la tienda (negro, blanco y rojo).

Recibe el diccionario de `reports.views._datos_reporte` y arma un PDF A4 con:
resumen en tarjetas, gráfico de ventas, medios de pago, categorías, productos
más vendidos, detalle de pedidos y variantes con poco stock.
"""

from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NEGRO = colors.HexColor("#0a0a0a")
TINTA = colors.HexColor("#141414")
ROJO = colors.HexColor("#b51f24")
ROJO_CLARO = colors.HexColor("#fbe9ea")
GRIS = colors.HexColor("#8d8d8d")
GRIS_LINEA = colors.HexColor("#e6e4e1")
FONDO = colors.HexColor("#f6f5f3")
VERDE = colors.HexColor("#15803d")

ANCHO, ALTO = A4
MARGEN = 16 * mm
UTIL = ANCHO - 2 * MARGEN
LOGO = Path(settings.BASE_DIR) / "core" / "static" / "img" / "logo.png"

MESES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]


def ars(valor):
    """$32.000 (formato argentino, sin centavos)."""
    n = int(round(Decimal(str(valor or 0))))
    signo = "-" if n < 0 else ""
    return f"{signo}${abs(n):,}".replace(",", ".")


def fecha_larga(d):
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


# ---------- Estilos de texto ----------
def _estilo(nombre, **kw):
    base = dict(fontName="Helvetica", fontSize=9, leading=12, textColor=TINTA)
    base.update(kw)
    return ParagraphStyle(nombre, **base)


ST_TITULO = _estilo("titulo", fontName="Helvetica-Bold", fontSize=13, leading=16, spaceBefore=4, spaceAfter=2)
ST_SUB = _estilo("sub", fontSize=8.5, textColor=GRIS, spaceAfter=8)
ST_CELDA = _estilo("celda", fontSize=8.5, leading=11)
ST_CELDA_DER = _estilo("celda_der", fontSize=8.5, leading=11, alignment=TA_RIGHT)
ST_VACIO = _estilo("vacio", fontSize=9, textColor=GRIS)


def _seccion(titulo, subtitulo=None):
    partes = [Paragraph(titulo, ST_TITULO)]
    partes.append(Paragraph(subtitulo, ST_SUB) if subtitulo else Spacer(1, 6))
    return partes


def _tabla(encabezado, filas, anchos, derecha=(), total=None):
    """Tabla con el estilo del panel: encabezado gris, filas con línea fina."""
    datos = [encabezado] + filas + ([total] if total else [])
    t = Table(datos, colWidths=anchos, repeatRows=1)
    estilo = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), GRIS),
        ("BACKGROUND", (0, 0), (-1, 0), FONDO),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
        ("TEXTCOLOR", (0, 1), (-1, -1), TINTA),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, GRIS_LINEA),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    for col in derecha:
        estilo.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
    if total:
        estilo += [
            ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 9),
            ("LINEABOVE", (0, -1), (-1, -1), 0.8, TINTA),
            ("LINEBELOW", (0, -1), (-1, -1), 0, colors.white),
        ]
    t.setStyle(TableStyle(estilo))
    return t


def _tarjetas(d):
    """Fila de 3 x 2 tarjetas con los números principales."""
    items = [
        (
            "VENTAS",
            ars(d["ventas_total"]),
            f"{d['cantidad_pedidos']} pedido{'s' if d['cantidad_pedidos'] != 1 else ''} pagado{'s' if d['cantidad_pedidos'] != 1 else ''}",
            True,
        ),
        ("GANANCIA", ars(d["ganancia_total"]), f"Margen {d['margen']}% · ya restados los descuentos", False),
        ("TICKET PROMEDIO", ars(d["ticket_promedio"]), "Lo que gasta cada cliente por compra", False),
        ("UNIDADES VENDIDAS", str(d["unidades"]), "Prendas que salieron", False),
        ("DESCUENTOS", ars(d["descuentos"]), "Otorgados por pagar con transferencia", False),
        ("STOCK BAJO", str(len(d["stock_bajo"])), "Variantes con 3 unidades o menos", False),
    ]
    celdas = []
    for etiqueta, valor, nota, destacada in items:
        color_txt = colors.white if destacada else TINTA
        color_nota = colors.HexColor("#f3c9cb") if destacada else GRIS
        celdas.append(
            [
                Paragraph(
                    etiqueta, _estilo("e", fontName="Helvetica-Bold", fontSize=7, textColor=color_nota, leading=9)
                ),
                Paragraph(valor, _estilo("v", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=color_txt)),
                Paragraph(nota, _estilo("n", fontSize=7.5, leading=10, textColor=color_nota)),
            ]
        )
    ancho = (UTIL - 2 * 6) / 3
    filas = [celdas[0:3], celdas[3:6]]
    t = Table(filas, colWidths=[ancho] * 3, rowHeights=[22 * mm] * 2, hAlign="LEFT")
    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, -1), FONDO),
        ("BACKGROUND", (0, 0), (0, 0), ROJO),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        # separación blanca entre tarjetas
        ("LINEAFTER", (0, 0), (1, -1), 6, colors.white),
        ("LINEBELOW", (0, 0), (-1, 0), 6, colors.white),
    ]
    t.setStyle(TableStyle(estilo))
    return t


def _grafico(d):
    """Barras de ventas por día (o por semana si el período es largo)."""
    if len(d["dias"]) <= 35:
        puntos = [(x["fecha"].strftime("%d/%m"), float(x["total"])) for x in d["dias"]]
        titulo = "Ventas por día"
    else:
        puntos = [(f"{w['start'].strftime('%d/%m')}", float(w["total"])) for w in d["weeks"]]
        titulo = "Ventas por semana"
    alto = 52 * mm
    dibujo = Drawing(UTIL, alto)
    chart = VerticalBarChart()
    chart.x, chart.y = 34, 18
    chart.width, chart.height = UTIL - 44, alto - 30
    valores = [p[1] for p in puntos] or [0]
    chart.data = [valores]
    chart.categoryAxis.categoryNames = [p[0] for p in puntos]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 6
    chart.categoryAxis.labels.fillColor = GRIS
    chart.categoryAxis.strokeColor = GRIS_LINEA
    chart.categoryAxis.tickDown = 0
    if len(puntos) > 16:  # se muestra una etiqueta cada tanto para que no se encimen
        paso = max(1, len(puntos) // 10)
        chart.categoryAxis.categoryNames = [p[0] if i % paso == 0 else "" for i, p in enumerate(puntos)]
    maximo = max(valores) or 1
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = maximo * 1.15
    chart.valueAxis.valueStep = max(1, round(maximo * 1.15 / 4))
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 6
    chart.valueAxis.labels.fillColor = GRIS
    chart.valueAxis.labelTextFormat = lambda v: ars(v) if v < 1000 else f"${v / 1000:.0f}k"
    chart.valueAxis.strokeColor = colors.white
    chart.valueAxis.gridStrokeColor = GRIS_LINEA
    chart.valueAxis.gridStrokeWidth = 0.4
    chart.valueAxis.visibleGrid = True
    chart.bars[0].fillColor = ROJO
    chart.bars[0].strokeColor = None
    chart.barSpacing = 1
    chart.groupSpacing = 3
    dibujo.add(chart)
    if not any(valores):
        dibujo.add(
            String(
                UTIL / 2,
                alto / 2,
                "Sin ventas en este período",
                fontName="Helvetica",
                fontSize=9,
                fillColor=GRIS,
                textAnchor="middle",
            )
        )
    return _seccion(titulo, "Total cobrado de pedidos pagados (Mercado Pago y transferencias confirmadas)") + [dibujo]


def _encabezado_y_pie(d):
    generado = timezone.localtime()

    def dibujar(canvas, doc):
        canvas.saveState()
        # Banda negra superior
        alto_banda = 30 * mm
        canvas.setFillColor(NEGRO)
        canvas.rect(0, ALTO - alto_banda, ANCHO, alto_banda, stroke=0, fill=1)
        canvas.setFillColor(ROJO)
        canvas.rect(0, ALTO - alto_banda - 1.6 * mm, ANCHO, 1.6 * mm, stroke=0, fill=1)
        x = MARGEN
        if LOGO.exists():
            canvas.saveState()
            circulo = canvas.beginPath()
            circulo.circle(x + 7 * mm, ALTO - 15 * mm, 7 * mm)
            canvas.clipPath(circulo, stroke=0, fill=0)
            canvas.drawImage(str(LOGO), x, ALTO - 22 * mm, 14 * mm, 14 * mm, mask="auto")
            canvas.restoreState()
            x += 18 * mm
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 20)
        canvas.drawString(x, ALTO - 15.5 * mm, "RAYO")
        ancho_rayo = canvas.stringWidth("RAYO", "Helvetica-Bold", 20)
        canvas.setFillColor(ROJO)
        canvas.drawString(x + ancho_rayo, ALTO - 15.5 * mm, ".")
        canvas.setFillColor(colors.HexColor("#9a9a9a"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(x, ALTO - 20.5 * mm, "INDUMENTARIA")
        # Título y período a la derecha
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 15)
        canvas.drawRightString(ANCHO - MARGEN, ALTO - 14 * mm, "Reporte de ventas")
        canvas.setFont("Helvetica", 8.5)
        canvas.setFillColor(colors.HexColor("#bdbdbd"))
        canvas.drawRightString(
            ANCHO - MARGEN, ALTO - 19.5 * mm, f"Del {fecha_larga(d['start'])} al {fecha_larga(d['end'])}"
        )
        # Pie
        canvas.setStrokeColor(GRIS_LINEA)
        canvas.setLineWidth(0.5)
        canvas.line(MARGEN, 14 * mm, ANCHO - MARGEN, 14 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRIS)
        canvas.drawString(MARGEN, 9.5 * mm, f"Rayo Indumentaria · Generado el {generado:%d/%m/%Y a las %H:%M}")
        canvas.drawRightString(ANCHO - MARGEN, 9.5 * mm, f"Página {doc.page}")
        canvas.restoreState()

    return dibujar


def generate_sales_pdf(d):
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGEN,
        rightMargin=MARGEN,
        topMargin=38 * mm,
        bottomMargin=20 * mm,
        title="Reporte de ventas - Rayo Indumentaria",
        author="Rayo Indumentaria",
    )
    h = []

    # 1. Resumen
    h += _seccion("Resumen del período", "Sólo se cuentan pedidos pagados (no los pendientes ni los cancelados).")
    h.append(_tarjetas(d))
    h.append(Spacer(1, 12))

    # 2. Gráfico
    h.append(KeepTogether(_grafico(d)))
    h.append(Spacer(1, 10))

    # 3. Medios de pago y categorías, lado a lado
    mitad = (UTIL - 10) / 2
    if d["por_metodo"]:
        filas = [
            [
                Paragraph(escape(m["metodo"] or "—"), ST_CELDA),
                str(m["n"]),
                ars(m["total"]),
                f"{round(m['total'] / d['ventas_total'] * 100) if d['ventas_total'] else 0}%",
            ]
            for m in d["por_metodo"]
        ]
        metodos = _tabla(
            ["MEDIO DE PAGO", "PEDIDOS", "TOTAL", "%"],
            filas,
            [mitad * 0.42, mitad * 0.18, mitad * 0.25, mitad * 0.15],
            derecha=(1, 2, 3),
        )
    else:
        metodos = Paragraph("Sin ventas en este período.", ST_VACIO)
    if d["por_categoria"]:
        filas = [
            [Paragraph(escape(c["categoria"] or "—"), ST_CELDA), str(c["unidades"]), ars(c["ingresos"])]
            for c in d["por_categoria"]
        ]
        categorias = _tabla(
            ["CATEGORÍA", "UNIDADES", "VENTAS"], filas, [mitad * 0.5, mitad * 0.2, mitad * 0.3], derecha=(1, 2)
        )
    else:
        categorias = Paragraph("Sin ventas en este período.", ST_VACIO)
    lado = Table(
        [[_seccion("Medios de pago") + [metodos], _seccion("Ventas por categoría") + [categorias]]],
        colWidths=[mitad + 5, mitad + 5],
    )
    lado.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 10),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
            ]
        )
    )
    h.append(lado)
    h.append(Spacer(1, 12))

    # 4. Productos más vendidos
    h += _seccion("Productos más vendidos", "Ordenados por unidades vendidas en el período.")
    if d["top_productos"]:
        filas = []
        for i, p in enumerate(d["top_productos"][:15], 1):
            filas.append(
                [
                    str(i),
                    Paragraph(f"<b>{escape(p['nombre'])}</b>", ST_CELDA),
                    p["categoria"],
                    str(p["cantidad"]),
                    ars(p["ingresos"]),
                    ars(p["ganancia"]),
                ]
            )
        tot_u = sum(p["cantidad"] for p in d["top_productos"])
        tot_i = sum(p["ingresos"] for p in d["top_productos"])
        tot_g = sum(p["ganancia"] for p in d["top_productos"])
        t = _tabla(
            ["#", "PRODUCTO", "CATEGORÍA", "UNIDADES", "VENTAS", "GANANCIA"],
            filas,
            [UTIL * 0.05, UTIL * 0.37, UTIL * 0.18, UTIL * 0.12, UTIL * 0.14, UTIL * 0.14],
            derecha=(3, 4, 5),
            total=["", "Total", "", str(tot_u), ars(tot_i), ars(tot_g)],
        )
        t.setStyle(TableStyle([("TEXTCOLOR", (0, 1), (0, -2), GRIS)]))
        h.append(t)
    else:
        h.append(Paragraph("Todavía no hay ventas en este período.", ST_VACIO))
    h.append(Spacer(1, 14))

    # 5. Detalle de pedidos
    h += _seccion(
        "Detalle de pedidos",
        f"{len(d['pedidos'])} pedido{'s' if len(d['pedidos']) != 1 else ''} pagado{'s' if len(d['pedidos']) != 1 else ''} en el período.",
    )
    if d["pedidos"]:
        filas = []
        for p in d["pedidos"]:
            cliente = (p.usuario.get_full_name() or p.usuario.username) if p.usuario_id else "—"
            metodo = (
                "Mercado Pago"
                if p.metodo_pago and "Mercado" in p.metodo_pago.nombre
                else ("Transferencia" if p.metodo_pago else "—")
            )
            filas.append(
                [
                    f"#{p.pk}",
                    timezone.localtime(p.fecha).strftime("%d/%m/%Y"),
                    Paragraph(escape(cliente), ST_CELDA),
                    metodo,
                    p.estado.nombre,
                    ars(p.descuento) if p.descuento else "—",
                    ars(p.total),
                ]
            )
        h.append(
            _tabla(
                ["PEDIDO", "FECHA", "CLIENTE", "PAGO", "ESTADO", "DESCUENTO", "TOTAL"],
                filas,
                [UTIL * 0.09, UTIL * 0.12, UTIL * 0.25, UTIL * 0.15, UTIL * 0.13, UTIL * 0.12, UTIL * 0.14],
                derecha=(5, 6),
                total=["", "", "Total", "", "", ars(d["descuentos"]), ars(d["ventas_total"])],
            )
        )
    else:
        h.append(Paragraph("No hubo pedidos pagados en este período.", ST_VACIO))
    h.append(Spacer(1, 14))

    # 6. Stock bajo
    bloque = _seccion("Para reponer", "Variantes visibles en la tienda con 3 unidades o menos (al día de hoy).")
    if d["stock_bajo"]:
        filas = [
            [
                Paragraph(escape(v.producto.nombre), ST_CELDA),
                v.color,
                v.talle,
                Paragraph(
                    f"<font color='{'#b51f24' if v.stock == 0 else '#141414'}'><b>{v.stock}</b></font>", ST_CELDA_DER
                ),
            ]
            for v in d["stock_bajo"]
        ]
        bloque.append(
            _tabla(
                ["PRODUCTO", "COLOR", "TALLE", "STOCK"],
                filas,
                [UTIL * 0.46, UTIL * 0.24, UTIL * 0.15, UTIL * 0.15],
                derecha=(3,),
            )
        )
    else:
        bloque.append(
            Paragraph("Todo bien: no hay variantes con poco stock.", _estilo("ok", fontSize=9, textColor=VERDE))
        )
    h.append(KeepTogether(bloque))

    dibujar = _encabezado_y_pie(d)
    doc.build(h, onFirstPage=dibujar, onLaterPages=dibujar)
    buffer.seek(0)

    nombre = f"reporte_ventas_{d['start']:%Y-%m-%d}_al_{d['end']:%Y-%m-%d}.pdf"
    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return response
