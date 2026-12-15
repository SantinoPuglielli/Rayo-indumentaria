from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    # Paso previo: datos de envío (obligatorios)
    path("envio/", views.datos_envio, name="envio"),
    # Transferencia bancaria
    path("transferencia/", views.pago_transferencia, name="pago_transferencia"),
    path("transferencia/<int:pedido_id>/", views.transferencia_datos, name="transferencia_datos"),
    # Mercado Pago
    path("mercadopago/", views.crear_preferencia, name="crear_preferencia"),
    path("retorno/", views.retorno, name="retorno"),
    path("webhook/", views.webhook, name="webhook"),
]
