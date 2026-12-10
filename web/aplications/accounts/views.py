from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from aplications.orders.models import Pedido

from .models import PerfilUsuario, Rol, UsuarioEstado


def _obtener_perfil(user):
    """Devuelve el perfil del usuario, creándolo si no existe (p. ej. superusuarios)."""
    perfil = PerfilUsuario.objects.filter(usuario=user).first()
    if perfil is None:
        rol, _ = Rol.objects.get_or_create(nombre="Administrador" if user.is_staff else "Cliente")
        estado, _ = UsuarioEstado.objects.get_or_create(nombre="Activo")
        perfil = PerfilUsuario.objects.create(usuario=user, rol=rol, estado=estado, direccion="")
    return perfil


def _username_unico(email):
    base = email.split("@")[0][:140] or "usuario"
    username, n = base, 1
    while User.objects.filter(username=username).exists():
        n += 1
        username = f"{base}{n}"
    return username


# REGISTRO DE USUARIOS
def register_view(request):
    """Registra usuarios con el rol 'Cliente'."""
    if request.method == "POST":
        nombre = (request.POST.get("nombre") or "").strip()
        apellido = (request.POST.get("apellido") or "").strip()
        email = (request.POST.get("email") or "").strip().lower()
        password = request.POST.get("password") or ""
        direccion = (request.POST.get("direccion") or "").strip()
        telefono = (request.POST.get("telefono") or "").strip()

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Ingresá un correo electrónico válido.")
            return redirect("accounts:register")

        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, "Ya existe una cuenta registrada con ese correo.")
            return redirect("accounts:register")

        try:
            validate_password(password, User(email=email, first_name=nombre, last_name=apellido))
        except ValidationError as e:
            for error in e.messages:
                messages.error(request, error)
            return redirect("accounts:register")

        with transaction.atomic():
            user = User.objects.create_user(
                username=_username_unico(email),
                first_name=nombre,
                last_name=apellido,
                email=email,
                password=password,
            )
            rol_cliente, _ = Rol.objects.get_or_create(nombre="Cliente")
            estado_activo, _ = UsuarioEstado.objects.get_or_create(nombre="Activo")
            PerfilUsuario.objects.create(
                usuario=user,
                rol=rol_cliente,
                estado=estado_activo,
                direccion=direccion,
                telefono=telefono,
            )

        messages.success(request, "Cuenta creada correctamente. Iniciá sesión para continuar.")
        return redirect("accounts:login")

    return render(request, "accounts/register.html")


# LOGIN (con correo electrónico o nombre de usuario)
def login_view(request):
    if request.method == "POST":
        identificador = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""

        user_obj = (
            User.objects.filter(email__iexact=identificador).first()
            or User.objects.filter(username=identificador).first()
        )
        user = authenticate(request, username=user_obj.username, password=password) if user_obj else None

        if user is None:
            messages.error(request, "Correo o contraseña incorrectos.")
            return redirect("accounts:login")

        login(request, user)
        if not request.POST.get("remember"):
            request.session.set_expiry(0)  # la sesión se cierra al cerrar el navegador
        messages.success(request, f"Bienvenido {user.first_name or user.username} 👋")

        siguiente = request.POST.get("next") or request.GET.get("next")
        if siguiente and url_has_allowed_host_and_scheme(
            siguiente, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(siguiente)

        perfil = PerfilUsuario.objects.filter(usuario=user).select_related("rol").first()
        if user.is_staff or (perfil and perfil.rol.nombre.lower() == "administrador"):
            return redirect("/admin/")
        return redirect("/")

    return render(request, "accounts/login.html")


# LOGOUT
def logout_view(request):
    logout(request)
    messages.info(request, "Cerraste sesión correctamente.")
    return redirect("/")


# PERFIL DE USUARIO
@login_required
def perfil_view(request):
    perfil = _obtener_perfil(request.user)

    if request.method == "POST":
        perfil.direccion = request.POST.get("direccion", perfil.direccion).strip()
        perfil.telefono = request.POST.get("telefono", perfil.telefono).strip()
        perfil.save()

        user = request.user
        user.first_name = request.POST.get("nombre", user.first_name).strip()
        user.last_name = request.POST.get("apellido", user.last_name).strip()
        nuevo_email = (request.POST.get("email") or user.email).strip().lower()
        if nuevo_email != user.email:
            if User.objects.filter(email__iexact=nuevo_email).exclude(pk=user.pk).exists():
                messages.error(request, "Ese correo ya está en uso por otra cuenta.")
                return redirect("accounts:perfil")
            user.email = nuevo_email
        user.save()

        messages.success(request, "Datos actualizados correctamente.")
        return redirect("accounts:perfil")

    return render(request, "accounts/perfil.html", {"perfil": perfil})


@login_required
def mis_pedidos_view(request):
    pedidos = Pedido.objects.filter(usuario=request.user).select_related("estado").order_by("-fecha")
    return render(request, "accounts/mis_pedidos.html", {"pedidos": pedidos})
