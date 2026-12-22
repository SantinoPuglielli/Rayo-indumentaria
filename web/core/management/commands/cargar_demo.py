"""
Carga un catálogo de ejemplo (categorías, productos, variantes, imágenes y
carrusel) usando las fotos de `web/demo/imagenes/`.

Las imágenes se guardan con el almacenamiento configurado, así que funciona
igual con archivos locales o con Cloudinary.

Uso:
    python manage.py cargar_demo            # sólo si no hay productos cargados
    python manage.py cargar_demo --forzar   # carga aunque ya haya productos
"""

from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog.models import (
    Categoria,
    Color,
    Producto,
    ProductoImagen,
    ProductoVariante,
    Talle,
)
from core.models import CarouselSlide

IMAGENES = Path(settings.BASE_DIR) / "demo" / "imagenes"

COLORES = {
    "Negro": "#111111",
    "Blanco": "#F5F5F5",
    "Azul": "#1F3A93",
    "Beige": "#D8C3A5",
    "Marrón": "#6F4E37",
    "Verde militar": "#4B5320",
    "Rojo": "#B51F24",
    "Verde": "#2E8B57",
    "Amarillo": "#F2C94C",
}
TALLES_ROPA = ["S", "M", "L", "XL"]

# nombre, categoría, descripción, precio compra, precio venta, talles, {color: [imágenes]}
PRODUCTOS = [
    (
        "Remera básica",
        "Remeras",
        "Remera de algodón peinado 24/1, corte regular.",
        "8000",
        "15000",
        TALLES_ROPA,
        {
            "Negro": ["remera_basica_negra.jpg"],
            "Azul": ["remera_basica_azul.jpg"],
            "Blanco": ["remera_blanca_lisa.jpg", "remera_basica_blanca_atras.jpg"],
        },
    ),
    (
        "Remera oversize beige",
        "Remeras",
        "Remera oversize de algodón, calce amplio.",
        "9500",
        "18000",
        TALLES_ROPA,
        {"Beige": ["remera_beige_frente.jpg", "remera_beige_atras.jpg", "remera_beige_modelo.jpg"]},
    ),
    (
        "Buzo básico con capucha",
        "Buzos",
        "Buzo de frisa con capucha y bolsillo canguro.",
        "18000",
        "32000",
        TALLES_ROPA,
        {
            "Marrón": ["buzo_basico_marron.jpg", "buzo_basico_marron_atras.jpg"],
            "Verde militar": ["buzo_basico_verde_militar.jpg"],
        },
    ),
    (
        "Buzo sin capucha",
        "Buzos",
        "Buzo cuello redondo de frisa liviana.",
        "16000",
        "29000",
        TALLES_ROPA,
        {"Marrón": ["buzo_sin_capucha_marron_frente.jpg", "buzo_sin_capucha_marron_atras.jpg"]},
    ),
    (
        "Campera bicolor",
        "Camperas",
        "Campera rompevientos blanca y azul.",
        "30000",
        "55000",
        TALLES_ROPA,
        {"Blanco": ["campera_blanca_y_azul.jpg"]},
    ),
    (
        "Pantalón cargo",
        "Pantalones",
        "Pantalón de gabardina con bolsillos laterales.",
        "19000",
        "35000",
        TALLES_ROPA,
        {"Azul": ["pantalon_azul.jpg"]},
    ),
    (
        "Gorro de lana",
        "Accesorios",
        "Gorro tejido de lana, talle único.",
        "4000",
        "9000",
        ["Único"],
        {
            "Negro": ["gorrito_lana_negro.jpg"],
            "Rojo": ["gorrito_lana_rojo.jpg"],
            "Verde": ["gorrito_lana_verde.jpg"],
            "Amarillo": ["gorrito_lana_amarillo.jpg"],
        },
    ),
]

# La primera diapositiva es la portada del inicio (se edita desde el panel).
CARRUSEL = [
    ("Vestí con energía", "Básicos de algodón, cortes actuales y precios reales.", "remera_beige_modelo.jpg"),
]
NUEVOS = {"Remera oversize beige", "Campera bicolor", "Gorro de lana"}
DESTACADOS = {"Buzo básico con capucha", "Remera básica"}


def _archivo(nombre):
    return File(open(IMAGENES / nombre, "rb"), name=nombre)


class Command(BaseCommand):
    help = "Carga productos de ejemplo con imágenes."

    def add_arguments(self, parser):
        parser.add_argument("--forzar", action="store_true", help="Cargar aunque ya existan productos.")

    @transaction.atomic
    def handle(self, *args, forzar=False, **options):
        if Producto.objects.exists() and not forzar:
            self.stdout.write("cargar_demo: ya hay productos cargados, no se hace nada (usá --forzar).")
            return

        for nombre, hex_ in COLORES.items():
            Color.objects.get_or_create(nombre=nombre, defaults={"codigo_hex": hex_})
        for nombre in TALLES_ROPA + ["Único"]:
            Talle.objects.get_or_create(nombre=nombre)

        for nombre, cat, desc, compra, venta, talles, colores in PRODUCTOS:
            if Producto.objects.filter(nombre=nombre).exists():
                continue
            categoria, _ = Categoria.objects.get_or_create(nombre=cat)
            primer_color = next(iter(colores))
            producto = Producto(
                nombre=nombre,
                descripcion=desc,
                categoria=categoria,
                talle_predeterminado=Talle.objects.get(nombre=talles[0]),
                color_predeterminado=Color.objects.get(nombre=primer_color),
                es_nuevo=nombre in NUEVOS,
                destacado=nombre in DESTACADOS,
            )
            producto.save()

            for color, imagenes in colores.items():
                for talle in talles:
                    ProductoVariante.objects.create(
                        producto=producto,
                        talle=talle,
                        color=color,
                        stock=10,
                        precio_compra=Decimal(compra),
                        precio_venta=Decimal(venta),
                    )
                for orden, img in enumerate(imagenes):
                    galeria = ProductoImagen(producto=producto, color=color, orden=orden)
                    with _archivo(img) as f:
                        galeria.imagen.save(f.name, f, save=True)
            # La foto principal es la primera de la galería (así el panel la marca como principal)
            producto.imagen = producto.imagenes.filter(color=primer_color).order_by("orden").first().imagen.name
            producto.save(update_fields=["imagen"])
            self.stdout.write(f"  + {nombre}")

        if not CarouselSlide.objects.exists():
            for orden, (titulo, subtitulo, img) in enumerate(CARRUSEL):
                slide = CarouselSlide(
                    title=titulo, subtitle=subtitulo, order=orden, button_text="Comprar ahora", button_url="/catalog/"
                )
                with _archivo(img) as f:
                    slide.image.save(f.name, f, save=True)

        self.stdout.write(self.style.SUCCESS("cargar_demo: catálogo de ejemplo cargado."))
