# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
from django.urls import path

from . import vistas

app_name = "reportes"
urlpatterns = [
    path("", vistas.mapa, name="mapa"),
    path("reportar/", vistas.reportar, name="reportar"),
    path("cerca/", vistas.cerca, name="cerca"),
    path("lluvia/", vistas.lluvia, name="lluvia"),
    path("informe/", vistas.informe, name="informe"),
    path("descargas/", vistas.descargas, name="descargas"),
    path("creditos/", vistas.creditos, name="creditos"),
    path("puntos/", vistas.puntos, name="puntos"),
    path("ubicar/", vistas.ubicar_lista, name="ubicar_lista"),
    path("ubicar/<str:id_publico>/", vistas.ubicar, name="ubicar"),
    path("mapa-del-tiempo/", vistas.tiempo, name="tiempo"),
    path("avisos/suscribir/", vistas.push_suscribir, name="push_suscribir"),
    path("r/<str:id_publico>/", vistas.ficha, name="ficha"),
    path("r/<str:id_publico>/confirmar/", vistas.confirmar, name="confirmar"),
    path("r/<str:id_publico>/mover/", vistas.mover, name="mover"),
    path("documento/<int:pk>/", vistas.documento, name="documento"),
    path("oficial/<int:pk>/", vistas.oficial, name="oficial"),
    path("oficial/<int:pk>/archivo/", vistas.oficial_archivo, name="oficial_archivo"),
    path("boletin/<int:pk>/", vistas.boletin, name="boletin"),
    path("app.webmanifest", vistas.manifiesto_app, name="manifiesto_app"),
    path("sw.js", vistas.service_worker, name="service_worker"),
    path("app.js", vistas.app_cargador, name="app_cargador"),
    path("app/", vistas.app_js, name="app_js"),
]
