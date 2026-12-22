from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("perfil/", views.perfil_view, name="perfil"),
    path("mis-pedidos/", views.mis_pedidos_view, name="mis_pedidos"),
    # Recuperar contraseña (manda un link por email)
    path(
        "recuperar/",
        auth_views.PasswordResetView.as_view(
            template_name="accounts/recuperar.html",
            email_template_name="accounts/recuperar_email.txt",
            subject_template_name="accounts/recuperar_asunto.txt",
            success_url=reverse_lazy("accounts:recuperar_enviado"),
        ),
        name="recuperar",
    ),
    path(
        "recuperar/enviado/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/recuperar_enviado.html",
        ),
        name="recuperar_enviado",
    ),
    path(
        "recuperar/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/recuperar_nueva.html",
            success_url=reverse_lazy("accounts:recuperar_listo"),
        ),
        name="recuperar_confirmar",
    ),
    path(
        "recuperar/listo/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/recuperar_listo.html",
        ),
        name="recuperar_listo",
    ),
]
