"""
Tests del flujo de compra. Mercado Pago se simula (mock), así que corren sin
internet ni credenciales:

    python manage.py test
"""

import hashlib
import hmac
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import PerfilUsuario, Rol, UsuarioEstado
from apps.catalog.models import Categoria, Producto, ProductoVariante
from apps.orders.models import Pedido, PedidoEstado
from apps.payments.models import MetodoPago, Pago

MP_SETTINGS = dict(
    DESCUENTO_TRANSFERENCIA=0,
    MERCADOPAGO_ACCESS_TOKEN="TEST-token",
    MERCADOPAGO_WEBHOOK_SECRET="",
    SITE_URL="https://tienda.test",
)


def _sdk_falso(pago=None, preferencia=None):
    sdk = mock.MagicMock()
    sdk.preference.return_value.create.return_value = preferencia or {
        "status": 201,
        "response": {
            "id": "pref-1",
            "init_point": "https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=pref-1",
        },
    }
    sdk.payment.return_value.get.return_value = {"status": 200, "response": pago or {}}
    return sdk


@override_settings(**MP_SETTINGS)
class FlujoDeCompraTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "cliente", "cliente@test.com", "Clave-segura-123", first_name="Ana", last_name="Pérez"
        )
        self.perfil = PerfilUsuario.objects.create(
            usuario=self.user,
            rol=Rol.objects.create(nombre="Cliente"),
            estado=UsuarioEstado.objects.create(nombre="Activo"),
            direccion="Calle Falsa 123",
            ciudad="Morón",
            provincia="Buenos Aires",
            codigo_postal="1708",
            telefono="11 2345 6789",
            dni="30123456",
        )
        producto = Producto.objects.create(
            nombre="Remera", descripcion="-", categoria=Categoria.objects.create(nombre="Remeras")
        )
        self.variante = ProductoVariante.objects.create(
            producto=producto,
            talle="M",
            color="Negro",
            stock=5,
            precio_compra=Decimal("800"),
            precio_venta=Decimal("1500.50"),
        )
        self.client.force_login(self.user)

    def _agregar_al_carrito(self, veces=1):
        for _ in range(veces):
            self.client.post(reverse("cart:add", args=[self.variante.pk]))

    def _pago_aprobado(self, pedido, payment_id=999, monto=None):
        return {
            "id": payment_id,
            "status": "approved",
            "external_reference": str(pedido.pk),
            "transaction_amount": float(monto if monto is not None else pedido.total),
            "currency_id": "ARS",
        }

    # ---------------- Carrito ----------------
    def test_no_se_puede_agregar_mas_que_el_stock(self):
        self._agregar_al_carrito(7)
        self.assertEqual(self.client.session["cart"][str(self.variante.pk)]["qty"], 5)

    def test_acciones_del_carrito_requieren_post(self):
        self.assertEqual(self.client.get(reverse("cart:clear")).status_code, 405)

    # ---------------- Transferencia ----------------
    def test_transferencia_crea_pedido_pendiente_y_vacia_carrito(self):
        self._agregar_al_carrito(2)
        resp = self.client.post(reverse("payments:pago_transferencia"))
        pedido = Pedido.objects.get()
        self.assertRedirects(resp, reverse("payments:transferencia_datos", args=[pedido.pk]))
        self.assertEqual(pedido.estado.nombre, PedidoEstado.PENDIENTE_PAGO)
        self.assertEqual(pedido.total, Decimal("3001.00"))
        self.assertEqual(pedido.metodo_pago.nombre, MetodoPago.TRANSFERENCIA)
        self.assertNotIn("cart", self.client.session)
        self.variante.refresh_from_db()
        self.assertEqual(self.variante.stock, 5)  # el stock se descuenta al confirmar el pago

        resp = self.client.get(reverse("payments:transferencia_datos", args=[pedido.pk]))
        self.assertContains(resp, "RAYO.INDUMENTARIA")

    def test_transferencia_por_get_no_esta_permitida(self):
        self.assertEqual(self.client.get(reverse("payments:pago_transferencia")).status_code, 405)

    def test_admin_confirma_transferencia_y_descuenta_stock_una_sola_vez(self):
        from apps.orders import services

        self._agregar_al_carrito(2)
        self.client.post(reverse("payments:pago_transferencia"))
        pedido = Pedido.objects.get()
        services.confirmar_pago(pedido.pk, MetodoPago.TRANSFERENCIA)
        services.confirmar_pago(pedido.pk, MetodoPago.TRANSFERENCIA)
        pedido.refresh_from_db()
        self.variante.refresh_from_db()
        self.assertEqual(pedido.estado.nombre, PedidoEstado.PAGADO)
        self.assertEqual(self.variante.stock, 3)
        self.assertEqual(Pago.objects.count(), 1)

        services.cancelar_pedido(pedido.pk)
        self.variante.refresh_from_db()
        self.assertEqual(self.variante.stock, 5)

    def test_admin_cambia_estado_a_pagado_y_luego_cancelado(self):
        from apps.orders import services

        self._agregar_al_carrito(2)
        self.client.post(reverse("payments:pago_transferencia"))
        pedido = Pedido.objects.get()

        anterior = pedido.estado
        pedido.estado = PedidoEstado.obtener(PedidoEstado.PAGADO)
        pedido.save()
        services.sincronizar_estado(pedido, anterior)
        self.variante.refresh_from_db()
        self.assertEqual(self.variante.stock, 3)
        self.assertEqual(pedido.pagos.count(), 1)

        anterior = pedido.estado
        pedido.estado = PedidoEstado.obtener(PedidoEstado.CANCELADO)
        pedido.save()
        services.sincronizar_estado(pedido, anterior)
        self.variante.refresh_from_db()
        self.assertEqual(self.variante.stock, 5)

    # ---------------- Mercado Pago ----------------
    def test_mercadopago_redirige_al_checkout(self):
        self._agregar_al_carrito()
        sdk = _sdk_falso()
        with mock.patch("mercadopago.SDK", return_value=sdk):
            resp = self.client.post(reverse("payments:crear_preferencia"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("mercadopago.com.ar/checkout", resp["Location"])

        datos = sdk.preference.return_value.create.call_args.args[0]
        pedido = Pedido.objects.get()
        self.assertEqual(datos["external_reference"], str(pedido.pk))
        self.assertEqual(datos["items"][0]["unit_price"], 1500.50)
        self.assertEqual(datos["auto_return"], "approved")
        self.assertTrue(datos["notification_url"].startswith("https://tienda.test/pago/webhook/"))
        # El carrito se conserva hasta que el pago se apruebe.
        self.assertIn("cart", self.client.session)

    def test_reintentar_pago_cancela_pedido_anterior_sin_pagar(self):
        self._agregar_al_carrito()
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso()):
            self.client.post(reverse("payments:crear_preferencia"))
            self.client.post(reverse("payments:crear_preferencia"))
        primero, segundo = Pedido.objects.order_by("pk")
        self.assertEqual(primero.estado.nombre, PedidoEstado.CANCELADO)
        self.assertEqual(segundo.estado.nombre, PedidoEstado.PENDIENTE_PAGO)

    def test_webhook_aprobado_confirma_pedido_y_es_idempotente(self):
        self._agregar_al_carrito(2)
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso()):
            self.client.post(reverse("payments:crear_preferencia"))
        pedido = Pedido.objects.get()

        sdk = _sdk_falso(pago=self._pago_aprobado(pedido))
        cuerpo = json.dumps({"type": "payment", "data": {"id": "999"}})
        with mock.patch("mercadopago.SDK", return_value=sdk):
            for _ in range(3):  # Mercado Pago puede mandar la misma notificación varias veces
                resp = self.client.post(
                    reverse("payments:webhook") + "?data.id=999&type=payment",
                    cuerpo,
                    content_type="application/json",
                )
                self.assertEqual(resp.status_code, 200)

        pedido.refresh_from_db()
        self.variante.refresh_from_db()
        self.assertEqual(pedido.estado.nombre, PedidoEstado.PAGADO)
        self.assertEqual(Pago.objects.filter(pedido=pedido).count(), 1)
        self.assertEqual(self.variante.stock, 3)
        self.assertEqual(Pedido.objects.count(), 1)

    def test_webhook_con_monto_distinto_no_confirma(self):
        self._agregar_al_carrito()
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso()):
            self.client.post(reverse("payments:crear_preferencia"))
        pedido = Pedido.objects.get()
        sdk = _sdk_falso(pago=self._pago_aprobado(pedido, monto=1))
        with mock.patch("mercadopago.SDK", return_value=sdk):
            self.client.post(reverse("payments:webhook") + "?data.id=999&type=payment")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado.nombre, PedidoEstado.PENDIENTE_PAGO)

    @override_settings(MERCADOPAGO_WEBHOOK_SECRET="secreto")
    def test_webhook_valida_la_firma(self):
        url = reverse("payments:webhook") + "?data.id=123&type=payment"
        resp = self.client.post(url, HTTP_X_SIGNATURE="ts=1,v1=firmafalsa", HTTP_X_REQUEST_ID="req-1")
        self.assertEqual(resp.status_code, 401)

        firma = hmac.new(b"secreto", b"id:123;request-id:req-1;ts:1;", hashlib.sha256).hexdigest()
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso(pago={"status": "pending"})):
            resp = self.client.post(url, HTTP_X_SIGNATURE=f"ts=1,v1={firma}", HTTP_X_REQUEST_ID="req-1")
        self.assertEqual(resp.status_code, 200)

    def test_retorno_consulta_el_pago_real(self):
        self._agregar_al_carrito()
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso()):
            self.client.post(reverse("payments:crear_preferencia"))
        pedido = Pedido.objects.get()

        # La URL dice "approved", pero Mercado Pago dice "rejected": manda Mercado Pago.
        rechazado = {**self._pago_aprobado(pedido), "status": "rejected"}
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso(pago=rechazado)):
            resp = self.client.get(reverse("payments:retorno") + "?payment_id=999&status=approved")
        self.assertContains(resp, "No se completó")

        with mock.patch("mercadopago.SDK", return_value=_sdk_falso(pago=self._pago_aprobado(pedido))):
            resp = self.client.get(reverse("payments:retorno") + "?payment_id=999&status=approved")
        self.assertContains(resp, "Pago aprobado")
        self.assertNotIn("cart", self.client.session)

    # ---------------- Datos de envío obligatorios ----------------
    def _sin_datos_de_envio(self):
        self.perfil.direccion = self.perfil.dni = ""
        self.perfil.save()

    def test_sin_datos_de_envio_no_se_puede_pagar(self):
        self._sin_datos_de_envio()
        self._agregar_al_carrito()
        for url, metodo in (("payments:pago_transferencia", "tr"), ("payments:crear_preferencia", "mp")):
            resp = self.client.post(reverse(url))
            self.assertRedirects(resp, reverse("payments:envio") + f"?metodo={metodo}")
        self.assertFalse(Pedido.objects.exists())

    def test_carrito_lleva_al_paso_de_envio(self):
        self._agregar_al_carrito()
        resp = self.client.get(reverse("cart:view"))
        self.assertContains(resp, f'action="{reverse("payments:envio")}"')
        resp = self.client.get(reverse("payments:envio") + "?metodo=tr")
        self.assertContains(resp, 'value="30123456"')
        self.assertContains(resp, "<option selected>Buenos Aires</option>", html=True)

    def test_envio_con_datos_incompletos_muestra_errores(self):
        self._sin_datos_de_envio()
        self._agregar_al_carrito()
        resp = self.client.post(
            reverse("payments:envio"),
            {
                "metodo": "tr",
                "nombre": "Ana",
                "apellido": "Pérez",
                "dni": "12",
                "telefono": "11 2345 6789",
                "direccion": "",
                "ciudad": "Morón",
                "provincia": "Narnia",
                "codigo_postal": "1708",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Completá la calle y el número.")
        self.assertContains(resp, "El DNI tiene que tener 7 u 8 números.")
        self.assertContains(resp, "Elegí una provincia de la lista.")
        self.assertFalse(Pedido.objects.exists())

    def test_envio_valido_guarda_datos_y_crea_pedido(self):
        self._sin_datos_de_envio()
        self._agregar_al_carrito()
        resp = self.client.post(
            reverse("payments:envio"),
            {
                "metodo": "tr",
                "nombre": "Juan",
                "apellido": "Gómez",
                "dni": "28.456.789",
                "telefono": "351 555-1234",
                "direccion": "San Martín 50",
                "ciudad": "Córdoba",
                "provincia": "Córdoba",
                "codigo_postal": "x5000",
                "indicaciones": "Timbre 2",
            },
        )
        pedido = Pedido.objects.get()
        self.assertRedirects(resp, reverse("payments:transferencia_datos", args=[pedido.pk]))
        self.assertEqual(pedido.envio_nombre, "Juan Gómez")
        self.assertEqual(pedido.envio_dni, "28456789")
        self.assertEqual(pedido.envio_telefono, "351 555-1234")
        self.assertIn("San Martín 50, Córdoba, Córdoba (X5000)", pedido.direccion)
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.dni, "28456789")
        self.assertEqual(pedido.whatsapp, "5493515551234")

    def test_envio_valido_con_mercadopago_va_al_checkout(self):
        self._agregar_al_carrito()
        datos = {
            "metodo": "mp",
            "nombre": "Ana",
            "apellido": "Pérez",
            "dni": "30123456",
            "telefono": "11 2345 6789",
            "direccion": "Calle Falsa 123",
            "ciudad": "Morón",
            "provincia": "Buenos Aires",
            "codigo_postal": "1708",
        }
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso()):
            resp = self.client.post(reverse("payments:envio"), datos)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp["Location"].startswith("https://www.mercadopago.com.ar/"))
        self.assertEqual(Pedido.objects.get().envio_dni, "30123456")


AVISOS = dict(
    RESEND_API_KEY="re_test",
    AVISO_VENTAS_EMAIL="duenio@test.com",
    AVISO_WHATSAPP_TELEFONO="+5491100000000",
    AVISO_WHATSAPP_APIKEY="123",
    AVISOS_EN_SEGUNDO_PLANO=False,
)


@override_settings(**MP_SETTINGS, **AVISOS)
class AvisoDeVentaTests(FlujoDeCompraTests.__base__):
    setUp = FlujoDeCompraTests.setUp
    _agregar_al_carrito = FlujoDeCompraTests._agregar_al_carrito
    _pago_aprobado = FlujoDeCompraTests._pago_aprobado

    def _llamadas(self, urlopen):
        return [c.args[0] for c in urlopen.call_args_list]

    def test_venta_con_mercadopago_avisa_por_mail_y_whatsapp(self):
        self._agregar_al_carrito(2)
        with mock.patch("mercadopago.SDK", return_value=_sdk_falso()):
            self.client.post(reverse("payments:crear_preferencia"))
        pedido = Pedido.objects.get()

        sdk = _sdk_falso(pago=self._pago_aprobado(pedido))
        with (
            mock.patch("mercadopago.SDK", return_value=sdk),
            mock.patch("urllib.request.urlopen") as urlopen,
            self.captureOnCommitCallbacks(execute=True),
        ):
            urlopen.return_value.__enter__.return_value.status = 200
            for _ in range(2):  # notificación repetida: se avisa una sola vez
                self.client.post(reverse("payments:webhook") + "?data.id=999&type=payment")

        mail, whatsapp = self._llamadas(urlopen)
        self.assertEqual(mail.full_url, "https://api.resend.com/emails")
        cuerpo = json.loads(mail.data)
        self.assertEqual(cuerpo["to"], ["duenio@test.com"])
        self.assertIn(f"Pedido #{pedido.pk}", cuerpo["subject"])
        self.assertIn("PAGADO con Mercado Pago", cuerpo["text"])
        self.assertIn("2 x Remera (Negro, talle M)", cuerpo["text"])
        self.assertIn("DNI 30123456", cuerpo["text"])
        self.assertIn("api.callmebot.com/whatsapp.php", whatsapp.full_url)
        self.assertIn("apikey=123", whatsapp.full_url)

    def test_pedido_por_transferencia_avisa_y_confirmarlo_no_vuelve_a_avisar(self):
        self._agregar_al_carrito()
        with mock.patch("urllib.request.urlopen") as urlopen, self.captureOnCommitCallbacks(execute=True):
            urlopen.return_value.__enter__.return_value.status = 200
            self.client.post(reverse("payments:pago_transferencia"))
        mail = self._llamadas(urlopen)[0]
        self.assertIn("falta confirmar el pago", json.loads(mail.data)["subject"])

        from apps.orders import services

        with mock.patch("urllib.request.urlopen") as urlopen, self.captureOnCommitCallbacks(execute=True):
            services.confirmar_pago(Pedido.objects.get().pk, MetodoPago.TRANSFERENCIA)
        urlopen.assert_not_called()

    def test_si_falla_el_aviso_la_compra_sigue(self):
        self._agregar_al_carrito()
        with (
            mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")),
            self.captureOnCommitCallbacks(execute=True),
        ):
            resp = self.client.post(reverse("payments:pago_transferencia"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Pedido.objects.count(), 1)
