from django.urls import path

from . import views

app_name = "panel"

urlpatterns = [
    path("", views.inicio, name="inicio"),
    # Pedidos
    path("pedidos/", views.pedidos, name="pedidos"),
    path("pedidos/<int:pk>/", views.pedido, name="pedido"),
    path("pedidos/<int:pk>/accion/", views.pedido_accion, name="pedido_accion"),
    # Productos
    path("productos/", views.productos, name="productos"),
    path("productos/nuevo/", views.producto_form, name="producto_nuevo"),
    path("productos/<int:pk>/", views.producto_form, name="producto_editar"),
    path("productos/<int:pk>/visible/", views.producto_visible, name="producto_visible"),
    path("productos/<int:pk>/eliminar/", views.producto_eliminar, name="producto_eliminar"),
    path("opciones/eliminar/", views.opcion_eliminar, name="opcion_eliminar"),
    # Otros
    path("categorias/", views.categorias, name="categorias"),
    path("clientes/", views.clientes, name="clientes"),
    path("registros/", views.registros, name="registros"),
    path("portada/", views.portada, name="portada"),
]
