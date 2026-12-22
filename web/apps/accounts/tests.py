from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import PerfilUsuario

CLAVE = "Clave-segura-123"


class RegistroTests(TestCase):
    def _registrar(self, **extra):
        datos = {
            "nombre": "Ana",
            "apellido": "Pérez",
            "email": "Ana@Test.com",
            "password": CLAVE,
            "password2": CLAVE,
            "terminos": "1",
            **extra,
        }
        return self.client.post(reverse("accounts:register"), datos)

    def test_registro_crea_cliente_con_perfil_e_inicia_sesion(self):
        resp = self._registrar()
        self.assertRedirects(resp, reverse("home"))
        user = User.objects.get(email="ana@test.com")
        self.assertEqual(PerfilUsuario.objects.get(usuario=user).rol.nombre, "Cliente")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_registro_valida_los_datos(self):
        self._registrar()
        self.client.logout()
        resp = self._registrar(password2="otra", terminos="")
        self.assertContains(resp, "Ya existe una cuenta registrada con ese correo.")
        self.assertContains(resp, "Las contraseñas no coinciden.")
        self.assertContains(resp, "Tenés que aceptar los términos y condiciones.")
        self.assertEqual(User.objects.count(), 1)


class LoginTests(TestCase):
    def setUp(self):
        self.cliente = User.objects.create_user("ana", "ana@test.com", CLAVE)
        self.admin = User.objects.create_user("duenio", "duenio@test.com", CLAVE, is_staff=True)

    def _login(self, usuario, **extra):
        return self.client.post(reverse("accounts:login"), {"username": usuario, "password": CLAVE, **extra})

    def test_cliente_entra_con_su_email_y_vuelve_a_la_tienda(self):
        self.assertRedirects(self._login("ANA@test.com"), reverse("home"))

    def test_administrador_va_al_panel(self):
        self.assertRedirects(self._login("duenio@test.com"), reverse("panel:inicio"))

    def test_clave_incorrecta(self):
        resp = self.client.post(reverse("accounts:login"), {"username": "ana@test.com", "password": "mal"})
        self.assertContains(resp, "El email o la contraseña no son correctos.")

    def test_no_redirige_a_otros_sitios(self):
        resp = self._login("ana@test.com", next="https://sitio-malicioso.example/")
        self.assertRedirects(resp, reverse("home"))


class PerfilTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ana", "ana@test.com", CLAVE)
        self.client.force_login(self.user)

    def test_requiere_iniciar_sesion(self):
        self.client.logout()
        resp = self.client.get(reverse("accounts:perfil"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp["Location"])

    def test_guardar_direccion(self):
        self.client.post(
            reverse("accounts:perfil"),
            {
                "accion": "direccion",
                "direccion": "Calle Falsa 123",
                "ciudad": "Morón",
                "provincia": "Buenos Aires",
                "codigo_postal": "1708",
            },
        )
        perfil = PerfilUsuario.objects.get(usuario=self.user)
        self.assertEqual(perfil.direccion_completa, "Calle Falsa 123, Morón, Buenos Aires (1708)")

    def test_cambiar_contrasena(self):
        self.client.post(
            reverse("accounts:perfil"),
            {
                "accion": "password",
                "actual": CLAVE,
                "nueva": "Otra-clave-456",
                "nueva2": "Otra-clave-456",
            },
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Otra-clave-456"))
