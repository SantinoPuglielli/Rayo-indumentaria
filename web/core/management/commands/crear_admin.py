"""
Crea el superusuario a partir de variables de entorno, si todavía no existe.
Pensado para hosts sin consola (como el plan gratuito de Render):

    DJANGO_SUPERUSER_USERNAME=admin
    DJANGO_SUPERUSER_EMAIL=admin@ejemplo.com
    DJANGO_SUPERUSER_PASSWORD=una-clave-larga-y-segura

Uso: python manage.py crear_admin
"""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from aplications.accounts.models import PerfilUsuario, Rol, UsuarioEstado


class Command(BaseCommand):
    help = "Crea el superusuario definido en DJANGO_SUPERUSER_* si no existe."

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
        if not username or not password:
            self.stdout.write("crear_admin: faltan DJANGO_SUPERUSER_USERNAME/PASSWORD, no se crea nada.")
            return

        User = get_user_model()
        user = User.objects.filter(username=username).first()
        if user:
            self.stdout.write(f"crear_admin: el usuario '{username}' ya existe.")
        else:
            user = User.objects.create_superuser(username=username, email=email, password=password)
            self.stdout.write(self.style.SUCCESS(f"crear_admin: superusuario '{username}' creado."))

        rol, _ = Rol.objects.get_or_create(nombre="Administrador")
        estado, _ = UsuarioEstado.objects.get_or_create(nombre="Activo")
        PerfilUsuario.objects.get_or_create(
            usuario=user, defaults={"rol": rol, "estado": estado, "direccion": ""}
        )
