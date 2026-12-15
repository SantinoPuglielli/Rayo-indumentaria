"""
Tests del panel de la tienda (/panel/): acceso, alta de productos con
talles y colores, acciones sobre pedidos y descuento por transferencia.
"""

import tempfile
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from aplications.accounts.models import PerfilUsuario, Rol, UsuarioEstado
from aplications.catalog.models import Categoria, Producto, ProductoVariante
from aplications.orders.models import Pedido


def _usuario(username, staff=False):
    user = User.objects.create_user(
        username, f"{username}@test.com", "Clave-segura-123", is_staff=staff, first_name="Ana", last_name="Pérez"
    )
    PerfilUsuario.objects.create(
        usuario=user,
        rol=Rol.objects.get_or_create(nombre="Administrador" if staff else "Cliente")[0],
        estado=UsuarioEstado.objects.get_or_create(nombre="Activo")[0],
        # Datos de envío completos (son obligatorios para comprar).
        direccion="Calle Falsa 123", ciudad="Morón", provincia="Buenos Aires",
        codigo_postal="1708", telefono="11 2345 6789", dni="30123456",
    )
    return user


class AccesoTests(TestCase):
    def test_login_con_email_lleva_al_admin_al_panel(self):
        _usuario("dueño", staff=True)
        resp = self.client.post(reverse("accounts:login"), {"username": "dueño@test.com", "password": "Clave-segura-123"})
        self.assertRedirects(resp, reverse("panel:inicio"))

    def test_cliente_vuelve_a_la_tienda(self):
        _usuario("cliente")
        resp = self.client.post(reverse("accounts:login"), {"username": "cliente@test.com", "password": "Clave-segura-123"})
        self.assertRedirects(resp, reverse("home"))

    def test_cliente_no_entra_al_panel(self):
        self.client.force_login(_usuario("cliente"))
        resp = self.client.get(reverse("panel:inicio"))
        self.assertRedirects(resp, reverse("home"))

    def test_anonimo_va_al_login(self):
        resp = self.client.get(reverse("panel:productos"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp["Location"])

    def test_boton_panel_solo_para_staff(self):
        self.client.force_login(_usuario("cliente"))
        self.assertNotContains(self.client.get(reverse("home")), reverse("panel:inicio"))
        self.client.force_login(_usuario("dueño", staff=True))
        self.assertContains(self.client.get(reverse("home")), reverse("panel:inicio"))


class PanelTests(TestCase):
    def setUp(self):
        self.client.force_login(_usuario("dueño", staff=True))
        self.categoria = Categoria.objects.create(nombre="Remeras")

    def test_todas_las_paginas_cargan(self):
        for nombre in ["inicio", "pedidos", "productos", "producto_nuevo", "categorias", "clientes", "registros", "portada"]:
            with self.subTest(nombre):
                self.assertEqual(self.client.get(reverse(f"panel:{nombre}")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reports:dashboard")).status_code, 200)

    def test_alta_de_producto_con_talles_y_colores(self):
        datos = {
            "nombre": "Buzo frisa", "descripcion": "Abrigado", "categoria": self.categoria.pk,
            "talles": ["S", "M"], "colores": ["Negro"], "color_nuevo": "Lila", "color_nuevo_hex": "#c8a2c8",
            "visible": "on", "es_nuevo": "on", "precio_compra": "10.000", "precio_venta": "21.500",
        }
        for color in ["Negro", "Lila"]:
            for talle in ["S", "M"]:
                datos[f"stock[{color}|{talle}]"] = "4"
        resp = self.client.post(reverse("panel:producto_nuevo"), datos)
        self.assertRedirects(resp, reverse("panel:productos"))

        producto = Producto.objects.get(nombre="Buzo frisa")
        self.assertTrue(producto.es_nuevo)
        self.assertEqual(producto.variantes.count(), 4)
        self.assertEqual(producto.stock_total, 16)
        self.assertEqual(producto.precio_desde, Decimal("21500"))

        # Al editar y destildar un talle, sus variantes se borran
        datos["talles"] = ["M"]
        self.client.post(reverse("panel:producto_editar", args=[producto.pk]), datos)
        self.assertEqual(set(producto.variantes.values_list("talle", flat=True)), {"M"})

    def test_alta_sin_precio_muestra_error(self):
        resp = self.client.post(reverse("panel:producto_nuevo"), {
            "nombre": "Sin precio", "categoria": self.categoria.pk, "talles": ["M"], "colores": ["Negro"],
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Poné el precio de venta")
        self.assertFalse(Producto.objects.filter(nombre="Sin precio").exists())

    def test_ocultar_producto(self):
        producto = Producto.objects.create(nombre="Gorro", descripcion="-", categoria=self.categoria)
        self.client.post(reverse("panel:producto_visible", args=[producto.pk]))
        producto.refresh_from_db()
        self.assertFalse(producto.visible)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("catalog:detail", args=[producto.pk])).status_code, 404)


@override_settings(DESCUENTO_TRANSFERENCIA=10)
class PedidosTests(TestCase):
    def setUp(self):
        self.cliente = _usuario("cliente")
        producto = Producto.objects.create(nombre="Remera", descripcion="-", categoria=Categoria.objects.create(nombre="R"))
        self.variante = ProductoVariante.objects.create(
            producto=producto, talle="M", color="Negro", stock=5,
            precio_compra=Decimal("800"), precio_venta=Decimal("1000"),
        )

    def _pedido_por_transferencia(self):
        self.client.force_login(self.cliente)
        self.client.post(reverse("cart:add", args=[self.variante.pk]), {"qty": 2})
        self.client.post(reverse("payments:pago_transferencia"))
        return Pedido.objects.get()

    def test_descuento_por_transferencia(self):
        pedido = self._pedido_por_transferencia()
        self.assertEqual(pedido.descuento, Decimal("200"))
        self.assertEqual(pedido.total, Decimal("1800"))

    def test_confirmar_enviar_y_entregar(self):
        pedido = self._pedido_por_transferencia()
        self.client.force_login(_usuario("dueño", staff=True))
        url = reverse("panel:pedido_accion", args=[pedido.pk])

        self.client.post(url, {"accion": "confirmar"})
        self.variante.refresh_from_db()
        self.assertEqual(self.variante.stock, 3)

        self.client.post(url, {"accion": "enviar", "numero_seguimiento": "AR123"})
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado.nombre, "Enviado")
        self.assertEqual(pedido.numero_seguimiento, "AR123")

        self.client.post(url, {"accion": "entregar"})
        pedido.refresh_from_db()
        self.assertEqual(pedido.paso_actual, 3)

    def test_volver_no_permite_redirigir_afuera(self):
        pedido = self._pedido_por_transferencia()
        self.client.force_login(_usuario("dueño", staff=True))
        resp = self.client.post(reverse("panel:pedido_accion", args=[pedido.pk]),
                                {"accion": "seguimiento", "volver": "//malicioso.com"})
        self.assertRedirects(resp, reverse("panel:pedido", args=[pedido.pk]))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="rayo-test-"))
class CorreccionesTests(TestCase):
    def setUp(self):
        self.cat = Categoria.objects.create(nombre="Accesorios")
        self.producto = Producto.objects.create(nombre="Gorro", descripcion="-", categoria=self.cat)
        for color in ["Amarillo", "Negro"]:
            ProductoVariante.objects.create(producto=self.producto, talle="Único", color=color, stock=5,
                                            precio_compra=Decimal("4000"), precio_venta=Decimal("9000"))

    def test_filtro_de_talles_sin_repetidos(self):
        resp = self.client.get(reverse("catalog:list"))
        self.assertEqual(resp.context["sizes"], ["Único"])

    def test_carrito_desplegable_muestra_la_foto_del_color(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from aplications.catalog.models import ProductoImagen
        gif = b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"
        ProductoImagen.objects.create(producto=self.producto, color="Negro", imagen=SimpleUploadedFile("negro.gif", gif))
        amarilla = ProductoImagen.objects.create(producto=self.producto, color="Amarillo",
                                                 imagen=SimpleUploadedFile("amarillo.gif", gif))
        variante = self.producto.variantes.get(color="Amarillo")
        self.client.post(reverse("cart:add", args=[variante.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        resp = self.client.get(reverse("cart:drawer"))
        self.assertContains(resp, amarilla.imagen.url)
        self.assertContains(resp, "Amarillo · Talle Único")

    def test_acciones_del_carrito_por_ajax_devuelven_json(self):
        variante = self.producto.variantes.first()
        self.client.post(reverse("cart:add", args=[variante.pk]))
        resp = self.client.post(reverse("cart:increase", args=[variante.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp.json()["total_items"], 2)

    def test_pdf_de_ventas(self):
        self.client.force_login(_usuario("dueño", staff=True))
        resp = self.client.get(reverse("reports:export_pdf"))
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content.startswith(b"%PDF"))
