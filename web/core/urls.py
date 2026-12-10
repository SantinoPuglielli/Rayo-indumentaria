from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("nosotros/", views.nosotros, name="nosotros"),
    path("preguntas-frecuentes/", views.preguntas_frecuentes, name="preguntas_frecuentes"),
    path("envios-devoluciones/", views.envios_devoluciones, name="envios_devoluciones"),
    path("politica-privacidad/", views.politica_privacidad, name="politica_privacidad"),
    path("terminos-condiciones/", views.terminos_condiciones, name="terminos_condiciones"),
]
