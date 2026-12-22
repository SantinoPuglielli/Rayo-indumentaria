# Create your models here.
from django.conf import settings
from django.db import models


class UsuarioEstado(models.Model):
    nombre = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name = "Estado de usuario"
        verbose_name_plural = "Estados de usuario"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Rol(models.Model):
    nombre = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name = "Rol"
        verbose_name_plural = "Roles"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Funcion(models.Model):
    nombre = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name = "Función"
        verbose_name_plural = "Funciones"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class RolFuncion(models.Model):
    rol = models.ForeignKey(Rol, on_delete=models.CASCADE, related_name="rol_funciones")
    funcion = models.ForeignKey(Funcion, on_delete=models.CASCADE, related_name="funcion_roles")

    class Meta:
        verbose_name = "Rol - Función"
        verbose_name_plural = "Roles - Funciones"
        unique_together = (("rol", "funcion"),)

    def __str__(self):
        return f"{self.rol} - {self.funcion}"


class PerfilUsuario(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    estado = models.ForeignKey(UsuarioEstado, on_delete=models.PROTECT, related_name="usuarios")
    direccion = models.CharField("Calle y número", max_length=255, blank=True)
    ciudad = models.CharField(max_length=100, blank=True)
    provincia = models.CharField(max_length=100, blank=True)
    codigo_postal = models.CharField("Código postal", max_length=12, blank=True)
    indicaciones = models.CharField(max_length=200, blank=True)
    telefono = models.CharField(max_length=30, blank=True)
    dni = models.CharField("DNI", max_length=12, blank=True)
    recibir_novedades = models.BooleanField(default=True)
    recibir_ofertas = models.BooleanField(default=True)
    rol = models.ForeignKey(Rol, on_delete=models.PROTECT, related_name="usuarios")

    class Meta:
        verbose_name = "Perfil de usuario"
        verbose_name_plural = "Perfiles de usuario"

    def __str__(self):
        return f"{self.usuario} ({self.rol})"

    @property
    def direccion_completa(self):
        partes = [self.direccion, self.ciudad, self.provincia]
        texto = ", ".join(p for p in partes if p)
        if self.codigo_postal:
            texto += f" ({self.codigo_postal})"
        if self.indicaciones:
            texto += f" · {self.indicaciones}"
        return texto
