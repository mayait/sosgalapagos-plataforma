# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
from django.urls import path
from django.views.generic import RedirectView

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
    path("ubicar/<str:id_publico>/irrelevante/", vistas.ubicar_irrelevante, name="ubicar_irrelevante"),
    # «Lluvia y viento» vive ahora en /clima/ (1-dic-2026). La vista y la plantilla se conservan
    # (vistas.tiempo, reportes/tiempo.html) por si hay que volver atrás. 302 hasta confirmarlo; luego 301.
    path("mapa-del-tiempo/", RedirectView.as_view(url="/clima/#cLluviaMapa", permanent=False), name="tiempo"),
    path("avisos/suscribir/", vistas.push_suscribir, name="push_suscribir"),
    path("r/<str:id_publico>/", vistas.ficha, name="ficha"),
    path("r/<str:id_publico>/confirmar/", vistas.confirmar, name="confirmar"),
    path("r/<str:id_publico>/mover/", vistas.mover, name="mover"),
    path("r/<str:id_publico>/irrelevante/", vistas.reporte_irrelevante, name="reporte_irrelevante"),
    path("documento/<int:pk>/", vistas.documento, name="documento"),
    path("oficial/<int:pk>/", vistas.oficial, name="oficial"),
    path("oficial/<int:pk>/archivo/", vistas.oficial_archivo, name="oficial_archivo"),
    path("boletin/<int:pk>/", vistas.boletin, name="boletin"),
    path("app.webmanifest", vistas.manifiesto_app, name="manifiesto_app"),
    path("sw.js", vistas.service_worker, name="service_worker"),
    path("app.js", vistas.app_cargador, name="app_cargador"),
    path("app/", vistas.app_js, name="app_js"),
]
