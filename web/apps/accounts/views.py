from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from apps.catalog.models import Favorito
from apps.orders.models import Pedido, PedidoEstado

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
    if request.user.is_authenticated:
        return redirect("accounts:perfil")
    datos = {}
    if request.method == "POST":
        nombre = (request.POST.get("nombre") or "").strip()
        apellido = (request.POST.get("apellido") or "").strip()
        email = (request.POST.get("email") or "").strip().lower()
        password = request.POST.get("password") or ""
        password2 = request.POST.get("password2") or ""
        datos = {"nombre": nombre, "apellido": apellido, "email": email}
        errores = []

        if not nombre:
            errores.append("Ingresá tu nombre.")
        try:
            validate_email(email)
        except ValidationError:
            errores.append("Ingresá un correo electrónico válido.")
        if email and User.objects.filter(email__iexact=email).exists():
            errores.append("Ya existe una cuenta registrada con ese correo.")
        if password != password2:
            errores.append("Las contraseñas no coinciden.")
        if not request.POST.get("terminos"):
            errores.append("Tenés que aceptar los términos y condiciones.")
        if not errores:
            try:
                validate_password(password, User(email=email, first_name=nombre, last_name=apellido))
            except ValidationError as e:
                errores.extend(e.messages)

        if errores:
            return render(request, "accounts/register.html", {"errores": errores, "datos": datos})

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
            PerfilUsuario.objects.create(usuario=user, rol=rol_cliente, estado=estado_activo, direccion="")

        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, f"¡Bienvenido/a, {user.first_name}! Tu cuenta ya está lista.")
        siguiente = request.POST.get("next")
        if siguiente and url_has_allowed_host_and_scheme(siguiente, allowed_hosts={request.get_host()}):
            return redirect(siguiente)
        return redirect("home")

    return render(request, "accounts/register.html", {"datos": datos, "next": request.GET.get("next", "")})


# LOGIN (con correo electrónico o nombre de usuario)
def login_view(request):
    """
    Un solo login para clientes y administradores. Si quien entra es
    administrador (staff), va directo al panel; si no, vuelve a la tienda.
    """
    siguiente = request.POST.get("next") or request.GET.get("next") or ""
    if request.method == "POST":
        identificador = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""

        user_obj = (
            User.objects.filter(email__iexact=identificador).first()
            or User.objects.filter(username=identificador).first()
        )
        user = authenticate(request, username=user_obj.username, password=password) if user_obj else None

        if user is None:
            return render(
                request,
                "accounts/login.html",
                {
                    "error": "El email o la contraseña no son correctos.",
                    "identificador": identificador,
                    "next": siguiente,
                },
            )

        login(request, user)
        if not request.POST.get("remember"):
            request.session.set_expiry(0)  # la sesión se cierra al cerrar el navegador
        messages.success(request, f"Hola, {user.first_name or user.username} 👋")

        if siguiente and url_has_allowed_host_and_scheme(
            siguiente, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(siguiente)
        if user.is_staff:
            return redirect("panel:inicio")
        return redirect("home")

    return render(request, "accounts/login.html", {"next": siguiente})


# LOGOUT
def logout_view(request):
    logout(request)
    messages.info(request, "Cerraste sesión. ¡Volvé pronto!")
    return redirect("home")


def _resumen_cuenta(user):
    pagados = Pedido.objects.filter(
        usuario=user, estado__tipo__in=[PedidoEstado.TIPO_EN_CURSO, PedidoEstado.TIPO_FINALIZADO]
    )
    return {
        "cant_pedidos": Pedido.objects.filter(usuario=user).count(),
        "cant_favoritos": Favorito.objects.filter(usuario=user).count(),
        "total_comprado": pagados.aggregate(t=Sum("total"))["t"] or 0,
    }


# PERFIL DE USUARIO (Mi cuenta > Mis datos)
@login_required
def perfil_view(request):
    perfil = _obtener_perfil(request.user)
    user = request.user

    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "datos":
            nuevo_email = (request.POST.get("email") or user.email).strip().lower()
            try:
                validate_email(nuevo_email)
            except ValidationError:
                messages.error(request, "Ingresá un correo electrónico válido.")
                return redirect("accounts:perfil")
            if User.objects.filter(email__iexact=nuevo_email).exclude(pk=user.pk).exists():
                messages.error(request, "Ese correo ya está en uso por otra cuenta.")
                return redirect("accounts:perfil")
            user.first_name = (request.POST.get("nombre") or "").strip()[:150]
            user.last_name = (request.POST.get("apellido") or "").strip()[:150]
            user.email = nuevo_email
            user.save()
            perfil.telefono = (request.POST.get("telefono") or "").strip()[:30]
            perfil.dni = "".join(c for c in (request.POST.get("dni") or "") if c.isdigit())[:12]
            perfil.save(update_fields=["telefono", "dni"])
            messages.success(request, "Guardamos tus datos personales.")

        elif accion == "direccion":
            for campo, largo in (
                ("direccion", 255),
                ("ciudad", 100),
                ("provincia", 100),
                ("codigo_postal", 12),
                ("indicaciones", 200),
            ):
                setattr(perfil, campo, (request.POST.get(campo) or "").strip()[:largo])
            perfil.save()
            messages.success(request, "Guardamos tu dirección de envío.")

        elif accion == "password":
            actual = request.POST.get("actual") or ""
            nueva = request.POST.get("nueva") or ""
            nueva2 = request.POST.get("nueva2") or ""
            if not user.check_password(actual):
                messages.error(request, "La contraseña actual no es correcta.")
            elif nueva != nueva2:
                messages.error(request, "Las contraseñas nuevas no coinciden.")
            else:
                try:
                    validate_password(nueva, user)
                except ValidationError as e:
                    for error in e.messages:
                        messages.error(request, error)
                else:
                    user.set_password(nueva)
                    user.save()
                    update_session_auth_hash(request, user)
                    messages.success(request, "Cambiaste tu contraseña.")

        elif accion == "preferencias":
            perfil.recibir_novedades = bool(request.POST.get("recibir_novedades"))
            perfil.recibir_ofertas = bool(request.POST.get("recibir_ofertas"))
            perfil.save(update_fields=["recibir_novedades", "recibir_ofertas"])
            messages.success(request, "Guardamos tus preferencias.")

        return redirect("accounts:perfil")

    return render(
        request,
        "accounts/perfil.html",
        {
            "perfil": perfil,
            "seccion": "datos",
            **_resumen_cuenta(user),
        },
    )


FILTROS_PEDIDOS = {
    "en_curso": ("En curso", [PedidoEstado.TIPO_INICIAL, PedidoEstado.TIPO_EN_CURSO]),
    "entregados": ("Entregados", [PedidoEstado.TIPO_FINALIZADO]),
    "cancelados": ("Cancelados", [PedidoEstado.TIPO_CANCELADO]),
}


@login_required
def mis_pedidos_view(request):
    base = Pedido.objects.filter(usuario=request.user)
    filtro = request.GET.get("estado")
    pedidos = base
    if filtro in FILTROS_PEDIDOS:
        pedidos = base.filter(estado__tipo__in=FILTROS_PEDIDOS[filtro][1])
    else:
        filtro = ""
    pedidos = (
        pedidos.select_related("estado", "metodo_pago")
        .prefetch_related("detalles__variante__producto")
        .order_by("-fecha")
    )
    tabs = [("", "Todos", base.count())] + [
        (k, label, base.filter(estado__tipo__in=tipos).count()) for k, (label, tipos) in FILTROS_PEDIDOS.items()
    ]
    return render(
        request,
        "accounts/mis_pedidos.html",
        {
            "pedidos": pedidos,
            "tabs": tabs,
            "filtro": filtro,
            "seccion": "pedidos",
            "transferencia": settings.TRANSFERENCIA,
            **_resumen_cuenta(request.user),
        },
    )
