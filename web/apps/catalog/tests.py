from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Categoria, Favorito, Producto, ProductoVariante


class CatalogoTests(TestCase):
    def setUp(self):
        remeras = Categoria.objects.create(nombre="Remeras")
        buzos = Categoria.objects.create(nombre="Buzos")
        self.remera = self._producto("Remera lisa", remeras, "Negro", "M", 15000)
        self.buzo = self._producto("Buzo canguro", buzos, "Gris", "L", 42000)

    def _producto(self, nombre, categoria, color, talle, precio):
        producto = Producto.objects.create(nombre=nombre, descripcion="-", categoria=categoria)
        ProductoVariante.objects.create(
            producto=producto,
            talle=talle,
            color=color,
            stock=5,
            precio_compra=Decimal(precio) / 2,
            precio_venta=Decimal(precio),
        )
        return producto

    def _nombres(self, **filtros):
        resp = self.client.get(reverse("catalog:list"), filtros)
        return {p.nombre for p in resp.context["products"]}

    def test_filtros(self):
        self.assertEqual(self._nombres(), {"Remera lisa", "Buzo canguro"})
        self.assertEqual(self._nombres(color="Gris"), {"Buzo canguro"})
        self.assertEqual(self._nombres(size="M"), {"Remera lisa"})
        self.assertEqual(self._nombres(pmax="20000"), {"Remera lisa"})
        self.assertEqual(self._nombres(category=str(self.buzo.categoria_id)), {"Buzo canguro"})
        self.assertEqual(self._nombres(q="canguro"), {"Buzo canguro"})

    def test_favoritos(self):
        url = reverse("catalog:toggle_favorito", args=[self.remera.pk])
        self.assertEqual(self.client.post(url).status_code, 302)  # pide iniciar sesión
        self.assertFalse(Favorito.objects.exists())

        self.client.force_login(User.objects.create_user("ana", "ana@test.com", "x"))
        self.assertEqual(self.client.get(url).status_code, 405)  # sólo por POST
        self.client.post(url)
        self.assertTrue(Favorito.objects.filter(producto=self.remera).exists())
        self.assertContains(self.client.get(reverse("catalog:favoritos")), "Remera lisa")
        self.client.post(url)
        self.assertFalse(Favorito.objects.exists())
