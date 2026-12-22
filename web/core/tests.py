from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Categoria, Producto, ProductoVariante


class PaginasPublicasTests(TestCase):
    """Las páginas de la tienda responden sin necesidad de iniciar sesión."""

    def setUp(self):
        self.producto = Producto.objects.create(
            nombre="Remera básica", descripcion="Algodón peinado", categoria=Categoria.objects.create(nombre="Remeras")
        )
        ProductoVariante.objects.create(
            producto=self.producto,
            talle="M",
            color="Negro",
            stock=3,
            precio_compra=Decimal("5000"),
            precio_venta=Decimal("15000"),
        )

    def test_paginas_institucionales(self):
        for nombre in (
            "home",
            "nosotros",
            "preguntas_frecuentes",
            "envios_devoluciones",
            "politica_privacidad",
            "terminos_condiciones",
        ):
            with self.subTest(pagina=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)

    def test_catalogo_y_ficha_de_producto(self):
        self.assertContains(self.client.get(reverse("catalog:list")), "Remera básica")
        resp = self.client.get(reverse("catalog:detail", args=[self.producto.pk]))
        self.assertContains(resp, "Remera básica")
        self.assertContains(resp, "$15.000")

    def test_producto_oculto_no_se_ve(self):
        self.producto.visible = False
        self.producto.save()
        self.assertNotContains(self.client.get(reverse("catalog:list")), "Remera básica")
        self.assertEqual(self.client.get(reverse("catalog:detail", args=[self.producto.pk])).status_code, 404)

    def test_boton_panel_solo_para_administradores(self):
        url_panel = reverse("panel:inicio")
        self.assertNotContains(self.client.get(reverse("home")), f'href="{url_panel}"')
        self.client.force_login(User.objects.create_user("duenio", "duenio@test.com", "x", is_staff=True))
        self.assertContains(self.client.get(reverse("home")), f'href="{url_panel}"')

    def test_panel_no_es_accesible_para_clientes(self):
        resp = self.client.get(reverse("panel:inicio"))
        self.assertNotEqual(resp.status_code, 200)
        self.client.force_login(User.objects.create_user("cliente", "cliente@test.com", "x"))
        self.assertNotEqual(self.client.get(reverse("panel:inicio")).status_code, 200)
