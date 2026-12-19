# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Pruebas del formulario, la ficha y la salida GeoJSON."""
import json
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from reportes import fotos
from reportes.models import Estado, Reporte

pytestmark = pytest.mark.django_db

DATOS = {"tipo": "agua_via", "lat": "-0.7435", "lon": "-90.3145", "profundidad": "rodilla"}


def foto_con_gps():
    imagen = Image.new("RGB", (40, 30), "navy")
    exif = imagen.getexif()
    gps = exif.get_ifd(fotos.ETIQUETA_GPS)
    gps[1], gps[2], gps[3], gps[4] = "S", (0, 44, 36.6), "W", (90, 18, 52.2)
    exif[fotos.ETIQUETA_GPS] = gps
    salida = BytesIO()
    imagen.save(salida, "JPEG", exif=exif)
    return SimpleUploadedFile("foto.jpg", salida.getvalue(), content_type="image/jpeg")


def prueba_crear_un_reporte_desde_el_formulario(client):
    respuesta = client.post("/riesgos/reportar/", DATOS)
    assert respuesta.status_code == 201
    r = Reporte.objects.get(id_publico=respuesta.json()["id"])
    assert r.tipo.codigo == "agua_via"
    assert r.gravedad == "no_pasar"  # sugerida por la profundidad «rodilla»
    assert r.estado == Estado.POR_VERIFICAR


def prueba_el_reporte_aparece_enseguida_en_el_geojson(client):
    nuevo = client.post("/riesgos/reportar/", DATOS).json()["id"]
    datos = json.loads(client.get("/riesgos/api/reportes/vivos.geojson").content)
    assert [f["properties"]["id"] for f in datos["features"]] == [nuevo]


def prueba_el_geojson_responde_sin_cambios_si_nada_cambio(client):
    client.post("/riesgos/reportar/", DATOS)
    primera = client.get("/riesgos/api/reportes/vivos.geojson")
    segunda = client.get("/riesgos/api/reportes/vivos.geojson", headers={"If-None-Match": primera["ETag"]})
    assert segunda.status_code == 304


def prueba_el_geojson_no_trae_nota_ni_foto(client):
    client.post("/riesgos/reportar/", {**DATOS, "nota": "Casa de Fulano"})
    assert b"Fulano" not in client.get("/riesgos/api/reportes/vivos.geojson").content


def prueba_sin_tipo_o_fuera_de_galapagos_se_rechaza(client):
    assert client.post("/riesgos/reportar/", {**DATOS, "tipo": ""}).status_code == 400
    assert client.post("/riesgos/reportar/", {**DATOS, "lat": "-2.19", "lon": "-79.88"}).status_code == 400
    assert Reporte.objects.count() == 0


def prueba_la_foto_se_guarda_sin_metadatos_y_da_la_ubicacion(client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    respuesta = client.post("/riesgos/reportar/", {"tipo": "agua_via", "foto": foto_con_gps()})
    assert respuesta.status_code == 201
    r = Reporte.objects.get()
    assert abs(r.punto.y - (-0.7435)) < 0.001 and abs(r.punto.x - (-90.3145)) < 0.001
    guardada = Image.open(r.foto.path)
    assert not guardada.getexif()  # ni ubicación ni modelo de teléfono


def prueba_la_nota_se_publica_al_instante_y_coordinacion_puede_ocultarla(client):
    ident = client.post("/riesgos/reportar/", {**DATOS, "nota": "El agua llega a la rodilla"}).json()["id"]
    assert "llega a la rodilla" in client.get(f"/riesgos/r/{ident}/").content.decode()
    Reporte.objects.update(contenido_visible=False)
    assert "llega a la rodilla" not in client.get(f"/riesgos/r/{ident}/").content.decode()


def prueba_dos_ya_bajo_desde_dos_telefonos_cierran_el_reporte(client):
    from django.test import Client

    ident = client.post("/riesgos/reportar/", DATOS).json()["id"]
    Client().post(f"/riesgos/r/{ident}/confirmar/", {"tipo": "ya_bajo"})
    assert Reporte.objects.get().estado == Estado.BAJANDO
    Client().post(f"/riesgos/r/{ident}/confirmar/", {"tipo": "ya_bajo"})
    assert Reporte.objects.get().estado == Estado.CERRADO


def prueba_el_mismo_telefono_no_cierra_solo(client):
    ident = client.post("/riesgos/reportar/", DATOS).json()["id"]
    client.post(f"/riesgos/r/{ident}/confirmar/", {"tipo": "ya_bajo"})
    client.post(f"/riesgos/r/{ident}/confirmar/", {"tipo": "ya_bajo"})
    assert Reporte.objects.get().estado == Estado.BAJANDO


def prueba_limite_de_reportes_por_dispositivo(client, settings):
    settings.LIMITE_REPORTES_HORA = 2
    for i in range(2):
        assert client.post("/riesgos/reportar/", {**DATOS, "lat": str(-0.74 - i * 0.01)}).status_code == 201
    assert client.post("/riesgos/reportar/", {**DATOS, "lat": "-0.70"}).status_code == 429


def prueba_el_mapa_nunca_dice_zona_segura(client):
    pagina = client.get("/riesgos/").content.decode().lower()
    assert "zona segura" not in pagina
    assert "sin reportes activos" in pagina


def prueba_el_mapa_lee_las_capas_de_lo_que_publica_mapas(client):
    # Principio de /mapas: toda capa se enciende, se apaga y se descarga.
    # Para eso el panel usa el mismo manifiesto y el mismo índice de descargas.
    configuracion = client.get("/riesgos/").context["configuracion"]
    assert configuracion["capasUrl"] == "/mapas/"
    assert configuracion["capasVariante"] == "completo"
    # El riesgo modelado y las quebradas arrancan encendidos también en el teléfono.
    assert {"lluvia", "hidrografia"} <= set(configuracion["capasSiempreGrupos"])


def prueba_el_mapa_abre_en_calles(client):
    assert client.get("/riesgos/").context["configuracion"]["baseInicial"] == "calles"


def prueba_el_mapa_no_lista_los_informes_en_pdf(client):
    # Los informes y mapas en PDF van solo en la portada del sitio.
    assert "informes" not in client.get("/riesgos/").content.decode().replace("/riesgos/informe/", "")
    assert client.get("/riesgos/informes/").status_code == 404


def prueba_el_relieve_del_3d_se_sirve_y_el_mar_da_404(client, settings, tmp_path):
    (tmp_path / "cota" / "8" / "63").mkdir(parents=True)
    (tmp_path / "teselas.json").write_text('{"cota": {"codificacion": "terrarium"}}')
    (tmp_path / "cota" / "8" / "63" / "128.png").write_bytes(b"png")
    settings.RELIEVE_DIR = tmp_path
    assert client.get("/riesgos/relieve3d/teselas.json").status_code == 200
    tesela = client.get("/riesgos/relieve3d/cota/8/63/128.png")
    assert tesela.status_code == 200 and "max-age" in tesela["Cache-Control"]
    assert client.get("/riesgos/relieve3d/cota/8/1/1.png").status_code == 404
    assert client.get("/riesgos/relieve3d/../ajustes.py").status_code in (400, 404)  # nada fuera de la carpeta


def prueba_se_puede_avisar_algo_bueno_y_donde_donar(client):
    bueno = client.post("/riesgos/reportar/", {"tipo": "algo_bueno", "lat": "-0.7408", "lon": "-90.3152", "nota": "Volvió la luz"})
    ayuda = client.post("/riesgos/reportar/", {"tipo": "donar_colaborar", "lat": "-0.7428", "lon": "-90.3108", "contacto": "05 252 0000"})
    assert bueno.status_code == 201 and ayuda.status_code == 201
    datos = json.loads(client.get("/riesgos/api/reportes/vivos.geojson").content)
    assert sorted(f["properties"]["clase"] for f in datos["features"]) == ["ayuda", "bueno"]
    ficha = client.get(f"/riesgos/r/{bueno.json()['id']}/").content.decode()
    assert "Ya no está" in ficha and "No pasar" not in ficha and "Pasar con cuidado" not in ficha


def prueba_los_peligros_siguen_llevando_su_clase(client):
    client.post("/riesgos/reportar/", DATOS)
    datos = json.loads(client.get("/riesgos/api/reportes/vivos.geojson").content)
    assert datos["features"][0]["properties"]["clase"] == "riesgo"


def prueba_el_formulario_ofrece_camara_y_galeria(client):
    pagina = client.get("/riesgos/reportar/").content.decode()
    assert 'capture="environment"' in pagina          # cámara
    assert pagina.count('type="file"') == 2            # y otra entrada sin «capture»: galería
    assert "Elegir de la galería" in pagina


def prueba_las_paginas_de_informe_y_descargas_abren(client):
    informe = client.get("/riesgos/informe/").content.decode()
    assert "Línea del tiempo" in informe and "Estación de lluvia" not in informe and "no es información oficial" in informe
    descargas = client.get("/riesgos/descargas/").content.decode()
    assert "Shapefile y GeoJSON" in descargas and "no datos oficiales" in descargas
    mapa = client.get("/riesgos/").content.decode()
    assert "/riesgos/informe/" in mapa and "/riesgos/descargas/" in mapa


# ── Créditos de los datos ───────────────────────────────────────────────────
def prueba_la_pagina_de_creditos_abre_y_se_enlaza_desde_la_firma(client):
    respuesta = client.get("/riesgos/creditos/")
    assert respuesta.status_code == 200
    html = respuesta.content.decode()
    assert "<title>Créditos de los datos · SOS Galápagos</title>" in html
    assert 'id="creditos"' in html and "mapa/creditos.js" in html
    # Lee lo que publica /mapas, como el panel de capas.
    assert json.loads(html.split('id="configuracion" type="application/json">', 1)[1].split("</script>", 1)[0])["capasUrl"] == "/mapas/"
    for pagina in ("/riesgos/", "/riesgos/descargas/", "/riesgos/puntos/"):
        assert 'href="/riesgos/creditos/"' in client.get(pagina).content.decode()


def prueba_la_pagina_de_creditos_no_muestra_a_quien_reporta(client):
    # Los apodos de los reportes ciudadanos no son créditos de datos: no salen aquí.
    client.post("/riesgos/reportar/", {**DATOS, "nombre": "Fulanita Reportera"})
    assert "Fulanita" not in client.get("/riesgos/creditos/").content.decode()


def prueba_el_mapa_lleva_la_atribucion_de_cada_capa():
    from pathlib import Path

    mapa = Path(__file__).resolve().parents[2] / "estaticos" / "mapa"
    capas = (mapa / "capas.js").read_text(encoding="utf-8")
    comun = (mapa / "comun.js").read_text(encoding="utf-8")
    # Cada fuente de MapLibre lleva su crédito: sale en la esquina del mapa con las capas encendidas.
    assert "attribution: atribucionMapa(capa)" in capas and "SOS.atribucionDe(c)" in capas
    # Si falta «atribucion», se usa «fuente»; lo compartido dice que un modelo de SOS no es oficial.
    assert "capa.atribucion || capa.fuente" in comun
    assert "Modelo de SOS Galápagos, no es un dato oficial." in comun and "· sosgalapagos.org" in comun


def prueba_la_lluvia_por_hora_se_recorta_al_periodo(client, monkeypatch):
    from reportes import clima

    monkeypatch.setattr(clima, "horario", lambda: {"inicio": "2026-11-21T00:00:00Z", "series": {"a/uno": {"lluvia_mm": [0, 1.5, None, 4, 9]}}})
    monkeypatch.setattr(clima, "estado", lambda: {"estaciones": [{"fuente": "a", "estacion": "uno", "nombre": "Uno", "isla": "Santa Cruz"}]})
    d = client.get("/riesgos/api/lluvia.json", {"desde": "2026-11-21T01:00:00Z", "hasta": "2026-11-21T03:00:00Z", "estacion": "a/uno"}).json()
    assert d["mm"] == [1.5, None, 4] and d["inicio"] == "2026-11-21T01:00:00Z"
    assert d["estaciones"] == [{"id": "a/uno", "nombre": "Uno", "isla": "Santa Cruz"}]
    sin = client.get("/riesgos/api/lluvia.json", {"desde": "2026-11-21T01:00:00Z", "hasta": "2026-11-21T03:00:00Z", "estacion": "no/existe"}).json()
    assert sin["mm"] == [] and sin["inicio"] is None


def prueba_el_geojson_dice_la_isla(client):
    from zonas.models import Zona
    from django.contrib.gis.geos import Polygon

    Zona.objects.create(nombre="Las Acacias", isla="Santa Cruz", geometria=Polygon.from_bbox((-90.32, -0.75, -90.31, -0.74)))
    client.post("/riesgos/reportar/", DATOS)
    p = json.loads(client.get("/riesgos/api/reportes/vivos.geojson?periodo=evento").content)["features"][0]["properties"]
    assert p["isla"] == "Santa Cruz" and p["zona"] == "Las Acacias"


def prueba_crear_aviso_de_coordinacion_con_titulo_fotos_y_plazo_largo(client, settings, tmp_path):
    from datetime import timedelta

    from django.core.management import call_command
    from django.utils import timezone

    settings.MEDIA_ROOT = tmp_path / "medios"
    fotos_dir = tmp_path / "entrada"
    fotos_dir.mkdir()
    for n in (1, 2):
        (fotos_dir / f"{n}.jpg").write_bytes(foto_con_gps().read())
    call_command(
        "crear_aviso", tipo="donar_colaborar", lat=-0.89553, lon=-89.60884, titulo="Centro de acopio USFQ San Cristóbal",
        nota="Se reciben víveres empacados y kits de higiene.", dias=14, foto=[str(fotos_dir / "1.jpg"), str(fotos_dir / "2.jpg")],
    )
    r = Reporte.objects.get()
    assert r.estado == Estado.CONFIRMADO and r.contenido_visible and r.tipo.icono == "corazon"
    assert r.vence_en > timezone.now() + timedelta(days=13)
    assert r.fotos_extra.count() == 1 and not Image.open(r.fotos_extra.get().foto.path).getexif()
    ficha = client.get(f"/riesgos/r/{r.id_publico}/").content.decode()
    assert "Centro de acopio USFQ San Cristóbal" in ficha and ficha.count("data-foto=") == 2
    p = json.loads(client.get("/riesgos/api/reportes/vivos.geojson").content)["features"][0]["properties"]
    assert p["titulo"] == "Centro de acopio USFQ San Cristóbal" and p["icono"] == "corazon" and p["clase"] == "ayuda"


@pytest.mark.django_db
def prueba_el_mapa_trae_buscador_y_enlaces_del_pie(client):
    """/riesgos/ es el mapa único: lleva el buscador, «Mis puntos», el menú del sitio y, bajo la firma, el código."""
    html = client.get("/riesgos/").content.decode()
    assert 'id="buscar-abrir"' in html and 'id="mis-puntos"' in html
    assert "mapa/buscar.js" in html
    menu = html[html.index("data-sos-menu"):html.index("</nav>")]
    assert 'href="/clima/"' in menu and 'href="/riesgos/descargas/"' in menu
    pie = html[html.index('class="firma"'):]
    assert "github.com/mayait/sosgalapagos-plataforma" in pie
    # El visor de /mapas ya no se enlaza: de /mapas/ solo se leen los datos.
    assert 'href="/mapas/"' not in html


@pytest.mark.django_db
def prueba_el_informe_se_llama_linea_del_tiempo(client):
    html = client.get("/riesgos/informe/").content.decode()
    assert "<h1 class=\"form-titulo\">Línea del tiempo</h1>" in html
    assert 'id="g-nav"' in html and 'id="saltos"' in html  # navegador para moverse rápido en el tiempo
    assert "no es información oficial" in html


@pytest.mark.django_db
def prueba_la_linea_del_tiempo_se_busca_se_filtra_y_se_comparte(client):
    html = client.get("/riesgos/informe/").content.decode()
    # Buscar por palabra, dejar solo lo que sigue en el mapa y quitar los filtros de un toque.
    assert 'id="f-buscar"' in html and 'id="f-vigentes"' in html and "Solo lo que sigue en el mapa" in html and 'id="f-quitar"' in html
    # El resultado se anuncia y, si no carga, se dice.
    assert 'id="resultado" aria-live="polite"' in html and 'id="aviso-carga"' in html
    assert 'id="cifra-ahora"' in html and "Siguen en el mapa" in html
    from pathlib import Path
    js = (Path(__file__).resolve().parents[2] / "estaticos" / "mapa" / "informe.js").read_text()
    assert "Sigue en el mapa hasta" in js and "Ya salió del mapa" in js and "Ver en el mapa" in js
    assert "data-compartir-dia" in js and "no es información oficial" in js   # lo que sale de la página lo dice
    assert "zona segura" not in js and "zona segura" not in html
    assert "Sin reportes activos" in js


@pytest.mark.django_db
def prueba_el_mapa_ofrece_ver_como_lista(client):
    # La lista es la línea del tiempo, en el menú del sitio (antes, una píldora «Ver como lista»).
    html = client.get("/riesgos/").content.decode()
    assert '<a href="/riesgos/informe/">Línea del tiempo</a>' in html


# ── Fase 2: puntos, contacto, daño en infraestructura, avisos ────────────────
def prueba_publicar_suma_puntos_y_guarda_el_nombre(client):
    r = client.post("/riesgos/reportar/", {**DATOS, "nombre": "  Lucía  "})
    assert r.status_code == 201
    d = r.json()
    assert d["puntos"] == 10 and d["total"] == 10 and d["nombre"] == "Lucía"
    # Avisar de lo mismo, ahí mismo, confirma y suma menos.
    d2 = client.post("/riesgos/reportar/", DATOS).json()
    assert d2["duplicado"] and d2["puntos"] == 2 and d2["total"] == 12
    tabla = client.get("/riesgos/puntos/").content.decode()
    assert "Lucía" in tabla and "<b>12</b>" in tabla


def prueba_la_tabla_muestra_como_vecino_a_quien_no_dio_nombre_y_nunca_telefonos(client):
    client.post("/riesgos/reportar/", DATOS)
    otro = client.__class__()
    otro.post("/riesgos/reportar/", {**DATOS, "lat": "-0.7300", "nombre": "0991234567"})  # un teléfono no es un nombre
    from reportes.models import Colaborador

    assert Colaborador.objects.count() == 2 and not Colaborador.objects.exclude(nombre="").exists()
    html = client.get("/riesgos/puntos/").content.decode()
    assert "0991234567" not in html
    assert all(c.apodo_publico == "Vecino" for c in Colaborador.objects.all())


def prueba_un_lugar_de_donacion_pide_telefono_de_contacto(client):
    sin = client.post("/riesgos/reportar/", {"tipo": "donar_colaborar", "lat": "-0.7428", "lon": "-90.3108"})
    assert sin.status_code == 400 and "teléfono de contacto" in sin.json()["error"]
    con = client.post("/riesgos/reportar/", {"tipo": "donar_colaborar", "lat": "-0.7428", "lon": "-90.3108", "contacto": "099-123-4567"})
    r = Reporte.objects.get(id_publico=con.json()["id"])
    assert r.contacto == "0991234567"
    # El teléfono del lugar se publica al instante, con la nota; coordinación puede ocultarlo.
    assert 'href="tel:0991234567"' in client.get(f"/riesgos/r/{r.id_publico}/").content.decode()
    Reporte.objects.filter(pk=r.pk).update(contenido_visible=False)
    assert "0991234567" not in client.get(f"/riesgos/r/{r.id_publico}/").content.decode()


def prueba_un_peligro_no_guarda_contacto(client):
    r = client.post("/riesgos/reportar/", {**DATOS, "contacto": "0991234567"})
    assert Reporte.objects.get(id_publico=r.json()["id"]).contacto == ""


def prueba_el_dano_en_infraestructura_dura_dias(client):
    r = client.post("/riesgos/reportar/", {"tipo": "dano_infraestructura", "lat": "-0.7435", "lon": "-90.3145", "nota": "Puente con la baranda caída"})
    assert r.status_code == 201
    reporte = Reporte.objects.get(id_publico=r.json()["id"])
    assert (reporte.vence_en - reporte.visto_en).days == 14
    assert "Daño en infraestructura pública" in client.get("/riesgos/reportar/").content.decode()


def prueba_el_formulario_explica_la_ubicacion(client):
    pagina = client.get("/riesgos/reportar/").content.decode()
    assert "pedirGps(true)" in pagina and "gps-aviso" in pagina
    assert "¿Cómo quieres aparecer en la tabla de vecinos?" in pagina and "Teléfono de contacto del lugar" in pagina
    # Cada campo con su etiqueta, y el apodo avisa de que es público.
    assert '<label class="campo-titulo" for="campo-apodo">' in pagina and 'id="campo-apodo"' in pagina
    assert "no pongas tu nombre completo ni una dirección" in pagina and 'for="campo-nota"' in pagina


def prueba_suscribirse_y_darse_de_baja_de_los_avisos(client, monkeypatch):
    from reportes import tareas
    from reportes.models import SuscripcionPush

    monkeypatch.setattr(tareas, "avisar_bienvenida", type("Tarea", (), {"enqueue": staticmethod(lambda pk: None)}))
    client.defaults["HTTP_ORIGIN"] = "http://testserver"  # el navegador siempre dice desde qué sitio llama

    datos = {"endpoint": "https://push.ejemplo.test/abc", "keys": {"p256dh": "BPk", "auth": "xyz"}}
    assert client.post("/riesgos/avisos/suscribir/", json.dumps(datos), content_type="application/json").json()["suscrito"] is True
    client.post("/riesgos/avisos/suscribir/", json.dumps(datos), content_type="application/json")  # dos veces no duplica
    assert SuscripcionPush.objects.count() == 1
    mala = client.post("/riesgos/avisos/suscribir/", json.dumps({"endpoint": "http://sin-cifrar"}), content_type="application/json")
    assert mala.status_code == 400
    client.post("/riesgos/avisos/suscribir/", json.dumps({**datos, "baja": True}), content_type="application/json")
    assert SuscripcionPush.objects.count() == 0


def prueba_sin_llaves_no_se_ofrecen_avisos_y_no_se_envia_nada(client, settings):
    from reportes import avisos

    settings.PUSH_PUBLICA = settings.PUSH_PRIVADA = ""
    assert avisos.enviar("t", "c", "/riesgos/") == 0
    assert '"pushPublica": ""' in client.get("/riesgos/").content.decode()


def prueba_el_mapa_ofrece_la_app_y_los_puntos(client):
    html = client.get("/riesgos/").content.decode()
    assert "data-sos-app" in html and 'src="/riesgos/app/"' in html and ">Vecinos que más avisan</a>" in html and 'href="/clima/"' in html
    sw = client.get("/riesgos/sw.js").content.decode()
    assert "addEventListener('push'" in sw and "notificationclick" in sw


def prueba_el_componente_de_la_app_sirve_en_todo_el_sitio(client, settings):
    settings.PUSH_PUBLICA, settings.PUSH_PRIVADA = "BPublica", "privada"
    assert "/riesgos/app/" in client.get("/riesgos/app.js").content.decode()  # el .js solo carga el componente
    js = client.get("/riesgos/app/")
    assert js["Content-Type"].startswith("text/javascript") and js["Cache-Control"] == "no-cache"
    codigo = js.content.decode()
    assert "publica: 'BPublica'" in codigo and "/riesgos/avisos/suscribir/" in codigo
    # En iPhone el permiso hay que pedirlo antes de esperar a nada más.
    assert codigo.index("Notification.requestPermission()") < codigo.index("await registro()")
    manifiesto = client.get("/riesgos/app.webmanifest").json()
    assert manifiesto["scope"] == "/" and manifiesto["start_url"] == "/riesgos/"
    assert {a["url"] for a in manifiesto["shortcuts"]} >= {"/clima/", "/riesgos/reportar/"}
    for pagina in ("/riesgos/informe/", "/riesgos/puntos/", "/riesgos/descargas/"):
        assert "data-sos-app" in client.get(pagina).content.decode()


def prueba_suscribirse_desde_la_portada_manda_un_aviso_de_prueba(client, monkeypatch, settings):
    from django.test import Client

    from reportes import tareas
    from reportes.models import SuscripcionPush

    enviados = []
    monkeypatch.setattr(tareas, "avisar_bienvenida", type("Tarea", (), {"enqueue": staticmethod(enviados.append)}))
    settings.DEBUG = False
    sin_csrf = Client(enforce_csrf_checks=True)  # la portada no tiene la cookie del formulario
    datos = json.dumps({"endpoint": "https://push.ejemplo.test/portada", "keys": {"p256dh": "BPk", "auth": "xyz"}})
    ajeno = sin_csrf.post("/riesgos/avisos/suscribir/", datos, content_type="application/json", headers={"Origin": "https://otro-sitio.test"})
    assert ajeno.status_code == 403
    propio = sin_csrf.post("/riesgos/avisos/suscribir/", datos, content_type="application/json", headers={"Origin": "http://testserver"})
    assert propio.json()["suscrito"] is True
    assert enviados == [SuscripcionPush.objects.get().pk]


def prueba_el_mapa_del_tiempo_ahora_vive_en_clima(client):
    # «Lluvia y viento» pasó a /clima/ (1-dic-2026): la ruta vieja redirige, sin romper enlaces guardados.
    r = client.get("/riesgos/mapa-del-tiempo/")
    assert r.status_code == 302 and r["Location"] == "/clima/#cLluviaMapa"


def prueba_la_vista_vieja_del_mapa_del_tiempo_se_conserva(rf):
    # La vista y su plantilla se quedan en el repo por si hay que volver atrás.
    from reportes import vistas

    pagina = vistas.tiempo(rf.get("/x/")).content.decode()
    assert "lluvia-mapa.js" in pagina and "/riesgos/api/clima/lluvia-mapa.json" in pagina
    assert "windy" not in pagina.lower()


def prueba_los_datos_del_mapa_de_lluvia_los_sirve_la_plataforma(client, settings, tmp_path):
    settings.CLIMA_SALIDA = str(tmp_path)
    assert client.get("/riesgos/api/clima/lluvia-mapa.json").status_code == 404      # todavía no se generó
    (tmp_path / "lluvia-mapa.json").write_text('{"generado": "x"}')
    r = client.get("/riesgos/api/clima/lluvia-mapa.json")
    assert r.status_code == 200 and b"".join(r.streaming_content) == b'{"generado": "x"}' and "max-age" in r["Cache-Control"]



# ── Documentos PDF de un reporte ─────────────────────────────────────────────
PDF = b"%PDF-1.4\n%prueba\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _reporte_con_documento(publico, settings, tmp_path):
    from reportes.models import DocumentoReporte, TipoRiesgo
    from django.contrib.gis.geos import Point

    settings.MEDIA_ROOT = tmp_path
    r = Reporte.objects.create(tipo=TipoRiesgo.objects.get(codigo="agua_via"), punto=Point(-90.3145, -0.7435, srid=4326))
    d = DocumentoReporte(reporte=r, titulo="Informe de campo", publico=publico,
                         archivo=SimpleUploadedFile("informe.pdf", PDF, content_type="application/pdf"))
    d.full_clean()
    d.save()
    return r, d


def prueba_un_documento_privado_solo_lo_ve_coordinacion(client, admin_client, settings, tmp_path):
    r, d = _reporte_con_documento(False, settings, tmp_path)
    assert client.get(f"/riesgos/documento/{d.pk}/").status_code == 404
    assert client.get(f"/riesgos/medios/{d.archivo.name}").status_code == 404   # tampoco por la ruta de las fotos
    assert "Informe de campo" not in client.get(f"/riesgos/r/{r.id_publico}/").content.decode()
    resp = admin_client.get(f"/riesgos/documento/{d.pk}/")
    assert resp.status_code == 200 and resp["Content-Type"] == "application/pdf" and "no-store" in resp["Cache-Control"]
    assert b"".join(resp.streaming_content) == PDF


def prueba_un_documento_publico_sale_en_la_ficha(client, settings, tmp_path):
    r, d = _reporte_con_documento(True, settings, tmp_path)
    assert f"/riesgos/documento/{d.pk}/" in client.get(f"/riesgos/r/{r.id_publico}/").content.decode()
    assert client.get(f"/riesgos/documento/{d.pk}/").status_code == 200


def prueba_solo_se_aceptan_pdf(settings, tmp_path):
    from django.core.exceptions import ValidationError
    from reportes.models import DocumentoReporte, TipoRiesgo
    from django.contrib.gis.geos import Point

    settings.MEDIA_ROOT = tmp_path
    r = Reporte.objects.create(tipo=TipoRiesgo.objects.get(codigo="agua_via"), punto=Point(-90.3145, -0.7435, srid=4326))
    d = DocumentoReporte(reporte=r, titulo="No es PDF", archivo=SimpleUploadedFile("x.pdf", b"hola", content_type="application/pdf"))
    with pytest.raises(ValidationError):
        d.full_clean()


# ── Corregir la ubicación desde el mapa ──────────────────────────────────────
def _reporte_simple():
    from django.contrib.gis.geos import Point
    from reportes.models import TipoRiesgo

    return Reporte.objects.create(tipo=TipoRiesgo.objects.get(codigo="agua_via"), punto=Point(-90.3145, -0.7435, srid=4326))


def prueba_coordinacion_corrige_la_ubicacion_al_momento_sin_pisar_el_original(client, admin_client):
    from django.contrib.admin.models import LogEntry

    r = _reporte_simple()
    assert "Corregir ubicación" in client.get(f"/riesgos/r/{r.id_publico}/").content.decode()  # ahora lo ve cualquiera
    resp = admin_client.post(f"/riesgos/r/{r.id_publico}/mover/", {"lat": "-0.740000", "lon": "-90.310000"})
    assert resp.status_code == 200 and "Ubicación corregida" in resp.content.decode()
    r.refresh_from_db()
    assert (round(r.punto.y, 6), round(r.punto.x, 6)) == (-0.74, -90.31)
    assert (round(r.punto_original.y, 6), round(r.punto_original.x, 6)) == (-0.7435, -90.3145)
    assert LogEntry.objects.filter(object_id=str(r.pk), change_message__contains="-0.743500, -90.314500").exists()
    from reportes import reglas

    assert reglas.volver_al_punto_original(r)
    r.refresh_from_db()
    assert (round(r.punto.y, 6), round(r.punto.x, 6)) == (-0.7435, -90.3145) and r.punto_original is None


def _otro(ip):
    from django.test import Client

    return Client(HTTP_CF_CONNECTING_IP=ip)


def prueba_una_persona_no_mueve_un_punto_tres_que_coinciden_si(client):
    r = _reporte_simple()
    resp = _otro("10.0.0.1").post(f"/riesgos/r/{r.id_publico}/mover/", {"lat": "-0.740000", "lon": "-90.310000"})
    assert resp.status_code == 200 and "2 personas más" in resp.content.decode()
    r.refresh_from_db()
    assert round(r.punto.y, 4) == -0.7435  # no se movió
    _otro("10.0.0.2").post(f"/riesgos/r/{r.id_publico}/mover/", {"lat": "-0.740200", "lon": "-90.310000"})  # a 22 m
    _otro("10.0.0.3").post(f"/riesgos/r/{r.id_publico}/mover/", {"lat": "-0.739800", "lon": "-90.310000"})
    r.refresh_from_db()
    assert round(r.punto.y, 4) == -0.74 and round(r.punto_original.y, 4) == -0.7435  # en el medio; el original queda


def prueba_propuestas_lejanas_no_coinciden(client):
    r = _reporte_simple()
    for i, lat in enumerate(("-0.740000", "-0.742000", "-0.738000")):  # a más de 200 m entre sí
        _otro(f"10.0.1.{i}").post(f"/riesgos/r/{r.id_publico}/mover/", {"lat": lat, "lon": "-90.310000"})
    r.refresh_from_db()
    assert r.punto_original is None


def prueba_irrelevante_saca_el_punto_del_mapa_con_una_marca_y_se_devuelve(client):
    """Basta un teléfono (Julián, 18-dic-2026). Nada se borra: coordinación lo devuelve."""
    from reportes import reglas
    from reportes.models import Marca
    from reportes.models import Reporte as R

    r = _reporte_simple()
    resp = _otro("10.0.2.1").post(f"/riesgos/r/{r.id_publico}/irrelevante/")
    assert "sale del mapa" in resp.content.decode()
    assert not R.objects.vivos().filter(pk=r.pk).exists() and not R.objects.del_mapa().filter(pk=r.pk).exists()
    assert R.objects.filter(pk=r.pk).exists() and Marca.objects.filter(reporte=r, aplicada=True).count() == 1
    r.refresh_from_db()
    assert reglas.devolver_al_mapa(r) and R.objects.vivos().filter(pk=r.pk).exists()
    assert not Marca.objects.filter(reporte=r, vigente=True).exists()  # las marcas viejas ya no cuentan


def prueba_irrelevante_con_umbral_mayor_pide_mas_personas(client, settings):
    from reportes.models import Reporte as R

    settings.MARCAS_IRRELEVANTE = 3
    r = _reporte_simple()
    for i in range(2):
        resp = _otro(f"10.0.2.{i}").post(f"/riesgos/r/{r.id_publico}/irrelevante/")
    assert "1 persona más" in resp.content.decode() and R.objects.vivos().filter(pk=r.pk).exists()
    _otro("10.0.2.9").post(f"/riesgos/r/{r.id_publico}/irrelevante/")
    assert not R.objects.vivos().filter(pk=r.pk).exists()


def prueba_un_punto_de_coordinacion_no_lo_saca_el_publico(client):
    from reportes.models import Reporte as R

    r = _reporte_simple()
    R.objects.filter(pk=r.pk).update(fuente="coordinador")
    for i in range(4):
        resp = _otro(f"10.0.3.{i}").post(f"/riesgos/r/{r.id_publico}/irrelevante/")
    assert "lo revisamos" in resp.content.decode() and R.objects.vivos().filter(pk=r.pk).exists()


def prueba_no_se_mueve_fuera_de_galapagos(admin_client):
    r = _reporte_simple()
    assert admin_client.post(f"/riesgos/r/{r.id_publico}/mover/", {"lat": "40.4", "lon": "-3.7"}).status_code == 400


# ── Compartir ────────────────────────────────────────────────────────────────
def prueba_un_enlace_compartido_trae_titulo_y_boton(client):
    r = _reporte_simple()
    pagina = client.get(f"/riesgos/?r={r.id_publico}").content.decode()
    assert 'property="og:title" content="Agua en la vía · SOS Galápagos"' in pagina
    assert f"/riesgos/?r={r.id_publico}" in pagina
    assert "no oficial" in pagina
    assert f'data-compartir="{r.id_publico}"' in client.get(f"/riesgos/r/{r.id_publico}/").content.decode()
    # un id que no existe muestra el mapa con los datos generales
    assert "Mapa de riesgos · SOS Galápagos" in client.get("/riesgos/?r=noexiste").content.decode()


# ── Menú del sitio ───────────────────────────────────────────────────────────
DESTINOS_MENU = [
    ("Inicio", "/"), ("Mapa de riesgos", "/riesgos/"), ("Clima", "/clima/"), ("Línea del tiempo", "/riesgos/informe/"),
    ("Reportar", "/riesgos/reportar/"), ("Necesito ayuda", "/#ayuda"), ("Quiero ayudar", "/#quieres-ayudar"),
    ("Ayúdanos a ubicar", "/riesgos/ubicar/"), ("Vecinos que más avisan", "/riesgos/puntos/"), ("Descargar capas", "/riesgos/descargas/"),
    ("Privacidad", "/privacidad"),
]


def prueba_descargas_enlaza_informes_clima_y_creditos(client):
    html = client.get("/riesgos/descargas/").content.decode()
    for enlace in ('href="/#informes"', 'href="/clima/?vista=ciencia"', 'href="/riesgos/creditos/"'):
        assert enlace in html, enlace


def prueba_la_tabla_de_puntos_se_llama_vecinos_que_mas_avisan(client):
    html = client.get("/riesgos/puntos/").content.decode()
    assert '<h1 class="form-titulo">Vecinos que más avisan</h1>' in html and "Top contributors" not in html


def prueba_el_menu_no_lleva_admin_ni_lluvia_y_viento(client):
    menu = _menu(client.get("/riesgos/informe/").content.decode())
    assert "/riesgos/admin/" not in menu and "/riesgos/mapa-del-tiempo/" not in menu and "Top contributors" not in menu
    manifiesto = client.get("/riesgos/app.webmanifest").json()
    assert "/riesgos/mapa-del-tiempo/" not in {a["url"] for a in manifiesto["shortcuts"]}


def _menu(html):
    inicio = html.index("data-sos-menu")
    return html[inicio:html.index("</nav>", inicio)]


@pytest.mark.parametrize("ruta", ["/riesgos/", "/riesgos/informe/", "/riesgos/descargas/", "/riesgos/puntos/"])
def prueba_el_menu_esta_en_cada_pagina_con_sus_destinos_en_orden(client, ruta):
    menu = _menu(client.get(ruta).content.decode())
    posiciones = [menu.index(f'<a href="{r}"') for _, r in DESTINOS_MENU]
    assert posiciones == sorted(posiciones)
    assert [n for n, _ in DESTINOS_MENU] == [menu[p:].split(">", 1)[1].split("<", 1)[0] for p in posiciones]
    # La página actual se marca entera, no por prefijo: «Inicio» no se enciende en todas.
    assert menu.count('aria-current="page"') == 1 and f'<a href="{ruta}" aria-current="page">' in menu
    # El aviso general y el 911, siempre.
    assert "Información de apoyo de SOS Galápagos (USFQ), no oficial." in menu and 'href="tel:911"' in menu
    assert "albergue" not in menu.lower()


def prueba_el_mapa_lleva_el_menu_flotante_sin_las_pildoras_viejas(client):
    html = client.get("/riesgos/").content.decode()
    assert 'data-sos-menu="flotante"' in html and 'class="atajos"' not in html and "Ver como lista" not in html


def prueba_las_paginas_ya_no_llevan_migas_ni_mira_tambien(client):
    for ruta in ["/riesgos/informe/", "/riesgos/descargas/", "/riesgos/puntos/"]:
        html = client.get(ruta).content.decode()
        assert 'class="migas"' not in html and "Mira también" not in html
        assert "Código abierto (Apache 2.0)" in html  # la firma conserva el aviso del código


def prueba_el_formulario_no_lleva_menu_pero_si_el_911(client):
    html = client.get("/riesgos/reportar/").content.decode()
    assert "data-sos-menu" not in html and 'class="form-911" href="tel:911"' in html and "no oficial" in html


def prueba_el_componente_pinta_el_menu_con_la_lista_de_destinos(client):
    import json as _json
    codigo = client.get("/riesgos/app/").content.decode()
    lista = _json.loads(codigo.split("const DESTINOS = ", 1)[1].split(";\n", 1)[0])
    assert [(d["nombre"], d["ruta"]) for d in lista] == DESTINOS_MENU
    assert "[data-sos-menu]" in codigo and "showModal" in codigo and "aria-expanded" in codigo


# ── Tiempos en palabras y caducidad ──────────────────────────────────────────
def prueba_la_ficha_dice_cuando_caduca_y_no_por_verificar(client):
    from reportes.templatetags.reportes_extras import _duracion

    r = _reporte_simple()
    ficha = client.get(f"/riesgos/r/{r.id_publico}/", headers={"HX-Request": "true"}).content.decode()
    assert "Se retira" in ficha and "hora de Galápagos" in ficha
    assert "Por verificar" not in ficha
    assert _duracion(5 * 60) == "5 minutos" and _duracion(3600) == "1 hora" and _duracion(12 * 86400) == "12 días"
    assert _duracion(2 * 3600 + 15 * 60) == "2 horas y 15 minutos" and _duracion(86400) == "1 día"


def _imagen_de_boletin(tmp_path):
    ruta = tmp_path / "boletin.jpg"
    Image.new("RGB", (60, 80), "white").save(ruta, "JPEG")
    return str(ruta)


def prueba_un_boletin_en_imagen_se_sube_avisa_y_abre_en_el_visor_con_boton_de_volver(client, settings, tmp_path, monkeypatch):
    """Un boletín publicado como foto: se guarda la imagen, el aviso dice solo qué pasó y lleva al visor, no al archivo."""
    from django.core.management import call_command

    from clima import alertas
    from clima.models import AvisoEnviado
    from reportes import avisos
    from reportes.models import Suceso, SuscripcionPush

    settings.MEDIA_ROOT = tmp_path
    settings.PUSH_PUBLICA = settings.PUSH_PRIVADA = "x"
    settings.IA_MODELO = ""
    mandados = []
    monkeypatch.setattr(avisos, "_entregar", lambda s, carga: mandados.append(json.loads(carga)) or True)
    monkeypatch.setattr(alertas, "es_de_noche", lambda ahora: False)
    SuscripcionPush.objects.create(direccion="https://push.test/a", p256dh="k", auth="a", temas=["oficiales"])
    SuscripcionPush.objects.create(direccion="https://push.test/b", p256dh="k", auth="a", temas=["lluvia"])

    call_command("oficial_agregar", "inamhi", archivo=_imagen_de_boletin(tmp_path), titulo="Boletín técnico del INAMHI",
                 resumen="Las lluvias previstas se desplazan un día.", fecha="2026-11-24T18:35", aviso="Las lluvias previstas se desplazan un día.")
    s = Suceso.objects.get()
    assert s.imagen and not s.archivo and s.imagen.name.startswith("boletines/") and s.destino == s.visor == f"/riesgos/oficial/{s.pk}/"
    # Solo a quien pidió «oficiales», y el aviso abre el visor.
    assert len(mandados) == 1 and mandados[0]["enlace"] == s.visor and mandados[0]["titulo"] == "Boletín técnico del INAMHI"
    assert mandados[0]["cuerpo"] == "Las lluvias previstas se desplazan un día."
    assert AvisoEnviado.objects.get(clave=f"suceso:{s.pk}").entregados == 1

    pagina = client.get(s.visor)
    html = pagina.content.decode()
    assert pagina.status_code == 200 and "text/html" in pagina["Content-Type"]
    assert "data-volver" in html and "← Volver" in html and 'class="docu-inicio" href="/"' in html
    assert s.imagen.url in html and "Boletín técnico del INAMHI" in html and "24 de noviembre de 2026, 18:35" in html
    from django.urls import resolve

    assert resolve(s.imagen.url).kwargs["path"] == s.imagen.name    # la imagen sale por la ruta de las fotos (los PDF de oficiales/ no)
    assert client.get(f"{s.visor}archivo/").status_code == 404     # no hay PDF


def prueba_un_pdf_oficial_se_ve_dentro_del_visor_y_se_baja_aparte(client, settings, tmp_path):
    from django.core.files.base import ContentFile

    from reportes.models import Suceso

    settings.MEDIA_ROOT = tmp_path
    s = Suceso(clase="oficial", institucion="coe", titulo="Resolución del COE", texto="Qué dice.")
    s.archivo.save("d.pdf", ContentFile(PDF), save=True)
    html = client.get(s.visor).content.decode()
    assert "data-volver" in html and f'data-pdf="{s.visor}archivo/"' in html and "terceros/pdfjs/pdf.min.js" in html and "Descargar el PDF" in html
    resp = client.get(f"{s.visor}archivo/")
    assert resp.status_code == 200 and resp["Content-Type"] == "application/pdf" and b"".join(resp.streaming_content) == PDF
    s.visible = False
    s.save()
    assert client.get(s.visor).status_code == 404 and client.get(f"{s.visor}archivo/").status_code == 404


def prueba_un_boletin_leido_solo_tiene_visor_con_volver_y_enlace_al_original(client):
    from clima.models import Boletin

    b = Boletin.objects.create(fuente="inamhi", tipo="advertencia", huella="v" * 64, numero="91", afecta_galapagos=True,
                               resumen="Lluvias de nivel alto en la región Insular.", enlace="https://inamhi.test/91.pdf", extraido_con="modelo")
    html = client.get(f"/riesgos/boletin/{b.pk}/").content.decode()
    assert "data-volver" in html and "Advertencia del INAMHI n.º 91" in html and "Lluvias de nivel alto" in html
    assert 'href="https://inamhi.test/91.pdf" target="_blank" rel="noopener"' in html and "Resumen automático" in html
    assert client.get("/riesgos/boletin/999999/").status_code == 404



@pytest.mark.django_db
def prueba_autor_publico_es_su_apodo_o_vecino(client):
    """En público solo sale el apodo que la persona eligió; sin apodo (o si coordinación lo ocultó), «Vecino»."""
    from reportes.models import Colaborador

    con = Colaborador.objects.create(nombre="Tortuga", huella="h1", puntos=5)
    sin = Colaborador.objects.create(nombre="", huella="h2", puntos=3)
    oculto = Colaborador.objects.create(nombre="Nombre impropio", huella="h3", puntos=2, visible=False)
    assert (con.apodo_publico, sin.apodo_publico, oculto.apodo_publico) == ("Tortuga", "Vecino", "Vecino")
    html = client.get("/riesgos/puntos/").content.decode()
    assert "Tortuga" in html and html.count("Vecino") >= 2 and "Nombre impropio" not in html
