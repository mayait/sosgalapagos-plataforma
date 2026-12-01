# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""La portada del sitio (sosgalapagos.org/), la privacidad y lo que el sitio sirve en la raíz.

Reemplaza a la portada de ResponseGrid, que se retiró. Las rutas viejas de esa plataforma
llevan con una redirección permanente a lo que hoy hace lo mismo (ver rutas.py).
"""
import re
from datetime import timedelta, timezone as dt_timezone

from django.conf import settings
from django.contrib.staticfiles import finders
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.utils import timezone
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_safe

from reportes import reglas as reglas_reportes
from reportes.models import PorUbicar

from . import ahora as lectura_ahora
from . import contenido, informes
from .models import Aviso, Categoria, Organizacion, Situacion

GALAPAGOS = dt_timezone(timedelta(hours=-6))
CACHE_SEGUNDOS = 60
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def hora_galapagos(fecha, con_dia=True):
    """«sábado 21 de noviembre, 16:00» en hora de Galápagos."""
    f = fecha.astimezone(GALAPAGOS)
    dia = f"{DIAS[f.weekday()]} {f.day} de {informes.MESES[f.month - 1]}" if con_dia else f"{f.day} de {informes.MESES[f.month - 1]}"
    return f"{dia}, {f:%H:%M}"


def fecha_corta(fecha):
    """«19 de noviembre», en hora de Galápagos."""
    f = fecha.astimezone(GALAPAGOS)
    return f"{f.day} de {informes.MESES[f.month - 1]}"


def una_frase(texto, largo=170):
    """La primera frase de un resumen, cortada si hace falta. En la portada va una como máximo."""
    texto = " ".join((texto or "").split())
    if not texto:
        return ""
    m = re.search(r"(?<=[.!?])\s", texto)
    frase = texto[: m.start()] if m else texto
    return frase if len(frase) <= largo else frase[: largo - 1].rsplit(" ", 1)[0] + "…"


def _enlace(url):
    return url if isinstance(url, str) and (url.startswith("https://") or url.startswith("/")) else ""


def advertencia_vigente(ahora=None):
    """La última advertencia del INAMHI que nombra a Galápagos y sigue vigente, o None.

    «Vigente» es lo mismo que en /clima/ y en la API (clima.oficiales.vigentes). En la portada
    va solo lo que dice el documento (número, título y vigencia), sin el nivel ni el resumen:
    esos los lee un modelo y pueden fallar.
    """
    from clima import oficiales

    for b in oficiales.vigentes(ahora):  # del más reciente al más antiguo
        if b["fuente"] == "INAMHI" and b["tipo"] == "advertencia" and b["afecta_galapagos"]:
            titulo = (b["titulo"] or "Advertencia meteorológica").strip()
            numero = (b["numero"] or "").strip()
            return {
                "titulo": f"N.º {numero}: {titulo}" if numero and numero not in titulo else titulo,
                "hasta_txt": hora_galapagos(b["vigente_hasta"]) if b["vigente_hasta"] else "",
                "emitido_txt": hora_galapagos(b["emitido"]) if b["emitido"] else "",
                "enlace": _enlace(b["enlace"]),
            }
    return None


# Cuánto vale en la portada un boletín sin fecha de fin: lo mismo que en /clima/ (clima.oficiales.vigentes).
DIAS_SIN_FIN = {"erfen": 16}
DIAS_SIN_FIN_OTROS = 5


def _tipo_boletin(d):
    """El tipo de Boletin (oleaje, erfen, sitrep…) de un documento de ultimos_oficiales, o "" si lo cargó coordinación."""
    from reportes.cronica import EN_PORTADA

    return next((tipo for inst, tipo, _n, que_es in EN_PORTADA if tipo and inst == d["institucion"] and que_es == d["que_es"]), "")


def _al_dia(d, ahora):
    """¿Sigue al día este documento? El que tiene fin, hasta su fin; el que no, unos días desde su fecha.

    Los informes y comunicados de coordinación (GAD, COE, Consejo de Gobierno) no vencen: se
    quedan hasta que llega el siguiente. Los boletines (INOCAR, SNGR) siguen la regla de /clima/.
    """
    tipo = _tipo_boletin(d)
    if not tipo:
        return True
    if d.get("vigente_hasta"):
        return d["vigente_hasta"] >= ahora
    return bool(d["fecha"]) and d["fecha"] >= ahora - timedelta(days=DIAS_SIN_FIN.get(tipo, DIAS_SIN_FIN_OTROS))


def boletines(ahora):
    """Lo último de cada institución (reportes.cronica.ultimos_oficiales) que sigue al día, sin repetir la advertencia del INAMHI.

    Fuera: el boletín cuyo periodo ya terminó (el de oleaje del 27 al 30 de noviembre no sale el 1 de
    diciembre) y el que el lector no pudo leer (sin resumen): una tarjeta sin una frase no le dice nada
    al vecino y el enlace suele estar roto. Todos siguen en la línea del tiempo («Todos los boletines»).
    """
    from reportes.cronica import ultimos_oficiales

    oficiales = ultimos_oficiales(ahora)
    inamhi, tarjetas = None, []
    for d in oficiales["documentos"]:
        if d["institucion"] == "inamhi":
            inamhi = inamhi or d
            continue
        leido_por_modelo = bool(_tipo_boletin(d))
        if not _al_dia(d, ahora) or (leido_por_modelo and not (d["resumen"] or "").strip()):
            continue
        # Del boletín, qué es («Boletín de oleaje»): su título lo arma el lector y suele ser un código.
        tarjetas.append({"nombre": d["nombre"], "que_es": d["que_es"], "titulo": d["que_es"] if leido_por_modelo else d["titulo"],
                         "frase": una_frase(d["resumen"]), "fecha": fecha_corta(d["fecha"]) if d["fecha"] else "", "enlace": _enlace(d["enlace"])})
    return {"tarjetas": tarjetas, "inamhi_enlace": _enlace(inamhi["enlace"]) if inamhi else "", "todos": oficiales["todos"]}


@require_safe
def portada(request):
    ahora = timezone.now()
    lista = informes.leer()
    for i in lista:
        i["fecha_txt"] = informes.fecha_larga(i["fecha"])
    organizaciones = list(Organizacion.objects.filter(visible=True))
    aliadas = [o for o in organizaciones if o.categoria == Categoria.ALIADA]
    situacion = list(Situacion.objects.vigentes(ahora))
    respuesta = render(request, "portada/portada.html", {
        "aviso": Aviso.objects.vigentes(ahora).first(),
        "ahora": lectura_ahora.leer(ahora),
        "puntos": lectura_ahora.puntos_activos(ahora),
        "advertencia": advertencia_vigente(ahora),
        "boletines": boletines(ahora),
        "situacion": situacion,
        "situacion_fecha": hora_galapagos(max(s.actualizado for s in situacion)) if situacion else "",
        # Si coordinación dice hoy algo de refugios, se lee ahí; si no, la portada no promete refugios abiertos.
        "refugio_hoy": any("refugio" in f"{s.tema} {s.texto}".lower() for s in situacion),
        "por_ubicar": PorUbicar.objects.publicos().count(),
        "cuenta_ubicar": reglas_reportes.cuenta_por_ubicar(),
        "correo": settings.PRIVACIDAD_CORREO,
        "con_donar": [o for o in aliadas if o.donar],
        "otras": [o for o in aliadas if not o.donar],
        "mascotas": [o for o in organizaciones if o.categoria == Categoria.MASCOTAS],
        "informes": lista[:2],
        "informes_resto": lista[2:],
        "informes_total": len(lista),
        "informes_url": settings.INFORMES_URL,
        "cont": contenido,
        "compartir": {
            "titulo": "SOS Galápagos · Lluvias de El Niño en Galápagos",
            "descripcion": "Qué pasa ahora en Galápagos con las lluvias: cómo está tu zona, cómo reportar y cómo pedir o dar ayuda. Emergencias: 911.",
            "imagen": request.build_absolute_uri(static("app/icono-512.png")),
            "url": request.build_absolute_uri("/"),
            "con_foto": False,
        },
    })
    # Caché corta: la lluvia medida cambia cada pocos minutos y Cloudflare no debe congelarla.
    respuesta["Cache-Control"] = f"public, max-age={CACHE_SEGUNDOS}, s-maxage={CACHE_SEGUNDOS}"
    return respuesta


@require_safe
def privacidad(request):
    """Una sola política para todo el sitio: portada, mapa de riesgos, WhatsApp, avisos, clima y la app."""
    return render(request, "portada/privacidad.html", {"correo": settings.PRIVACIDAD_CORREO, "actualizada": settings.PRIVACIDAD_ACTUALIZADA})


@require_GET
@cache_control(max_age=86400)
def robots(request):
    sitio = request.build_absolute_uri("/").rstrip("/")
    texto = "\n".join([
        "User-agent: *",
        "Allow: /",
        "Disallow: /riesgos/admin/",
        "Disallow: /riesgos/api/",
        "Disallow: /riesgos/documento/",
        "Disallow: /riesgos/avisos/",
        f"Sitemap: {sitio}/sitemap.xml",
        "",
    ])
    return HttpResponse(texto, content_type="text/plain; charset=utf-8")


@require_GET
@cache_control(max_age=3600)
def sitemap(request):
    sitio = request.build_absolute_uri("/").rstrip("/")
    rutas = ["/", "/riesgos/", "/riesgos/informe/", "/clima/", "/riesgos/descargas/", "/privacidad"]
    urls = "".join(f"<url><loc>{sitio}{r}</loc></url>" for r in rutas)
    return HttpResponse(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                        content_type="application/xml")


def _estatico(ruta, tipo):
    archivo = finders.find(ruta)
    if not archivo:
        raise Http404
    respuesta = FileResponse(open(archivo, "rb"), content_type=tipo)
    respuesta["Cache-Control"] = "public, max-age=86400"
    return respuesta


@require_GET
def icono(request):
    """/icon.svg: el isotipo de la marca. Lo usa de favicon el panel de /clima/."""
    return _estatico("marca/usfq-isotipo-color.svg", "image/svg+xml")


@require_GET
def icono_png(request, tamano):
    """/icons/icon-192.png y -512.png: los iconos de la app vieja, ahora los de la plataforma."""
    return _estatico(f"app/icono-{tamano}.png", "image/png")


@require_GET
def sw_retirado(request):
    """/sw.js: el service worker de la portada vieja (ResponseGrid) se quita solo.

    Los teléfonos que lo instalaron vuelven a pedir este archivo. Este borra las copias que
    guardó («reliefhub-…»), se da de baja y recarga las pestañas abiertas. El de la app
    actual vive en /riesgos/sw.js y no se toca.
    """
    codigo = """// SOS Galápagos: retira el service worker de la portada anterior.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k.startsWith('reliefhub-')) await caches.delete(k);
  await self.registration.unregister();
  for (const c of await self.clients.matchAll({ type: 'window' })) c.navigate(c.url);
})()));
"""
    respuesta = HttpResponse(codigo, content_type="text/javascript")
    respuesta["Cache-Control"] = "no-cache"
    return respuesta
