# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Pruebas de lo que sube la Mac cada hora (POST /riesgos/api/ingesta/whatsapp)."""
from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from reportes import fotos
from reportes.models import EstadoUbicar, PorUbicar, Reporte

pytestmark = pytest.mark.django_db
URL = "/riesgos/api/ingesta/whatsapp"
LLAVE = "llave-de-prueba"


@pytest.fixture(autouse=True)
def llave(settings):
    settings.INGESTA_LLAVE = LLAVE


def foto(color="seagreen", gps=False):
    imagen = Image.new("RGB", (400, 300), color)
    salida = BytesIO()
    if gps:
        exif = imagen.getexif()
        g = exif.get_ifd(fotos.ETIQUETA_GPS)
        g[1], g[2], g[3], g[4] = "S", (0, 44, 36.6), "W", (90, 18, 52.2)
        exif[fotos.ETIQUETA_GPS] = g
        imagen.save(salida, "JPEG", exif=exif)
    else:
        imagen.save(salida, "JPEG")
    return SimpleUploadedFile("foto.jpg", salida.getvalue(), content_type="image/jpeg")


def subir(client, llave=LLAVE, **campos):
    datos = {"id_origen": "wa:0123456789abcdef", "visto_en": (timezone.now() - timedelta(hours=2)).isoformat(), "texto": "Se desbordó la quebrada", **campos}
    return client.post(URL, datos, headers={"X-Llave": llave})


def prueba_sin_llave_no_entra(client):
    assert subir(client, llave="otra", foto=foto()).status_code == 403
    assert not PorUbicar.objects.exists()


def prueba_sin_ubicacion_va_a_ayudanos_a_ubicar(client):
    r = subir(client, foto=foto(), tipo="quebrada")
    assert r.status_code == 200 and r.json()["destino"] == "ubicar"
    item = PorUbicar.objects.get()
    assert item.estado == EstadoUbicar.PENDIENTE and item.foto and not item.reporte
    assert item in PorUbicar.objects.publicos()


def prueba_con_ubicacion_segura_va_al_mapa(client):
    r = subir(client, foto=foto(), lat="-0.7435", lon="-90.3145", tipo="agua_via")
    assert r.json()["destino"] == "mapa"
    reporte = Reporte.objects.get(id_publico=r.json()["reporte"])
    assert reporte.fuente == "whatsapp" and reporte.foto and reporte.contenido_visible
    assert reporte.nota == "Se desbordó la quebrada"


def prueba_dos_veces_lo_mismo_no_duplica(client):
    subir(client, foto=foto())
    r = subir(client, foto=foto())
    assert r.json()["ya"] is True
    assert PorUbicar.objects.count() == 1


def prueba_foto_que_pide_revision_no_se_publica(client):
    r = subir(client, foto=foto(), revisar="1", motivo="persona en primer plano")
    assert r.json()["destino"] == "revision"
    assert PorUbicar.objects.publicos().count() == 0


def prueba_con_ubicacion_y_revision_sale_el_punto_sin_la_foto(client):
    r = subir(client, foto=foto(), lat="-0.7435", lon="-90.3145", revisar="1", motivo="menor")
    reporte = Reporte.objects.get(id_publico=r.json()["reporte"])
    assert not reporte.foto
    item = PorUbicar.objects.get()
    assert item.estado == EstadoUbicar.REVISION and item.reporte == reporte


def prueba_el_servidor_vuelve_a_limpiar(client):
    subir(client, foto=foto(gps=True), texto="Llamen al 0991234567, está feo")
    item = PorUbicar.objects.get()
    assert "0991234567" not in item.texto
    item.foto.open("rb")
    from PIL import Image as I

    assert not I.open(item.foto).getexif()  # la foto se guarda sin metadatos


def prueba_la_misma_foto_de_otro_grupo_no_se_pide_dos_veces(client):
    subir(client, foto=foto("tomato"))
    r = subir(client, foto=foto("tomato"), id_origen="wa:fedcba9876543210")
    assert r.json()["destino"] == "repetida"
    assert PorUbicar.objects.publicos().count() == 1


@pytest.mark.parametrize("campos", [
    {"id_origen": "NO VALE"},
    {"visto_en": "ayer"},
    {"lat": "-2.19", "lon": "-79.88"},
    {"texto": "", "foto": None},
])
def prueba_lo_que_no_vale_se_rechaza(client, campos):
    datos = {"foto": foto(), **campos}
    if datos.get("foto") is None:
        datos.pop("foto")
    assert subir(client, **datos).status_code == 400


def prueba_limite_por_hora(client, settings):
    settings.INGESTA_LIMITE_HORA = 1
    subir(client, foto=foto())
    assert subir(client, foto=foto("navy"), id_origen="wa:1111111111111111").status_code == 429


# ── Solo se pide ubicar lo que revela un riesgo o mejora el mapa (Julián, 1-dic-2026) ──
@pytest.mark.parametrize("texto", [
    "Solo llamaron a 43 de los damnificados q presentamos la documentación y pasamos la Inspección",
    "Donde el zapatero había un cuarto en 3er piso con baño privado, en el Mirador más arribita del terminal terrestre.",
    "Acaba de parar la lluvia en Santa Rosa",
    "No se ponga nerviosa la encañada esa cae al divino niño y esa ya esta desviada. Cero nervio",
    "¿Alguien sabe si ya se puede pasar por la vía a Bellavista?",
])
def prueba_texto_sin_foto_que_no_revela_riesgo_se_guarda(client, texto):
    r = subir(client, texto=texto)
    assert r.status_code == 200 and r.json()["destino"] == "guardada"
    item = PorUbicar.objects.get()
    assert item.estado == EstadoUbicar.DESCARTADO and item.motivo_revision
    assert item not in PorUbicar.objects.publicos()


def prueba_texto_sin_foto_muy_relevante_si_se_pide_ubicar(client):
    r = subir(client, texto="Se desbordó la quebrada frente a la escuela, el agua llega a la rodilla")
    assert r.json()["destino"] == "ubicar"
    assert PorUbicar.objects.get() in PorUbicar.objects.publicos()


def prueba_texto_relevante_que_el_clasificador_ve_poco_riesgoso_se_guarda(client):
    r = subir(client, texto="Se desbordó la quebrada frente a la escuela", clasificacion='{"riesgo": 0.2}')
    assert r.json()["destino"] == "guardada"


def prueba_foto_que_no_muestra_la_emergencia_se_guarda(client):
    r = subir(client, foto=foto(), texto="Se desbordó la quebrada", clasificacion='{"muestra": 0.1}')
    assert r.json()["destino"] == "guardada"
    r = subir(client, id_origen="wa:otro0123456789", foto=foto("tomato"), texto="", clasificacion='{"muestra": 0.9}')
    assert r.json()["destino"] == "ubicar"


def prueba_guardar_y_devolver_no_borra_nada():
    from reportes import reglas

    item = PorUbicar.objects.create(visto_en=timezone.now(), texto="hay un cuarto en arriendo", estado=EstadoUbicar.REVISION)
    assert reglas.guardar_sin_ubicar(item, "prueba")
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.DESCARTADO
    assert reglas.devolver_a_la_cola(item)
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.REVISION and PorUbicar.objects.count() == 1


def prueba_la_orden_de_depurar_ensaya_y_luego_aplica():
    from io import StringIO

    from django.core.management import call_command

    malo = PorUbicar.objects.create(visto_en=timezone.now(), texto="Solo llamaron a 43 de los damnificados")
    bueno = PorUbicar.objects.create(visto_en=timezone.now(), texto="Se desbordó la quebrada frente a la escuela")
    salida = StringIO()
    call_command("ubicar_depurar", stdout=salida)
    assert "Salen: 1" in salida.getvalue() and "Quedan: 1" in salida.getvalue()
    malo.refresh_from_db()
    assert malo.estado == EstadoUbicar.PENDIENTE  # el ensayo no cambia nada
    call_command("ubicar_depurar", "--aplicar", stdout=StringIO())
    malo.refresh_from_db(); bueno.refresh_from_db()
    assert malo.estado == EstadoUbicar.DESCARTADO and bueno.estado == EstadoUbicar.PENDIENTE
    call_command("ubicar_depurar", "--devolver", malo.id_publico, stdout=StringIO())
    malo.refresh_from_db()
    assert malo.estado == EstadoUbicar.PENDIENTE


def prueba_la_cuenta_separa_fotos_de_avisos(client):
    subir(client, foto=foto())
    subir(client, id_origen="wa:texto0123456789", texto="Se desbordó la quebrada frente a la escuela")
    pagina = client.get("/riesgos/ubicar/")
    assert pagina.context["total"] == 2 and pagina.context["total_fotos"] == 1 and pagina.context["total_textos"] == 1
    assert "1 foto y 1 aviso sin foto" in pagina.content.decode()


@pytest.mark.parametrize("texto", ["Santa Rosa full lluvia", "Si Parte alta", "", "Vecinos tengo ropa para regalar", "les pido su ayuda"])
def prueba_con_foto_entra_aunque_el_texto_sea_vago(client, texto):
    # Julián, 1-dic-2026: «casi todos los que tenían foto sí eran relevantes». Ante la duda con foto, entra.
    r = subir(client, foto=foto(), texto=texto, clasificacion='{"muestra": 0.6}')
    assert r.json()["destino"] == "ubicar"


def prueba_foto_sin_nada_que_ubicar_se_guarda(client):
    r = subir(client, foto=foto(), texto="", clasificacion='{"muestra": 0.1}')
    assert r.json()["destino"] == "guardada"


def prueba_negocio_o_callejon_cuentan_como_lugar(client):
    r = subir(client, texto="Callejón cuatro está inundado, lodo purito")
    assert r.json()["destino"] == "ubicar"


def prueba_el_mismo_texto_de_una_rafaga_se_pide_ubicar_una_vez():
    from io import StringIO

    from django.core.management import call_command

    ahora = timezone.now()
    primero = PorUbicar.objects.create(visto_en=ahora, texto="Precaución, se desbordó la encañada del Carmen")
    segundo = PorUbicar.objects.create(visto_en=ahora + timedelta(minutes=1), texto="Precaución, se desbordó la encañada del Carmen")
    call_command("ubicar_depurar", "--aplicar", stdout=StringIO())
    primero.refresh_from_db(); segundo.refresh_from_db()
    assert primero.estado == EstadoUbicar.PENDIENTE and segundo.estado == EstadoUbicar.DESCARTADO
    assert primero.id_publico in segundo.motivo_revision


def prueba_el_mismo_texto_con_otra_foto_se_guarda_al_llegar(client):
    subir(client, foto=foto(), texto="Precaución, se desbordó la encañada del Carmen")
    r = subir(client, id_origen="wa:segunda0123456789", foto=foto("tomato"), texto="Precaución, se desbordó la encañada del Carmen")
    assert r.json()["destino"] == "guardada"


@pytest.mark.parametrize("texto", [
    "Buenas tardes desde el sábado k fue la 2 inundación no dan agua en calle E entre Duncan y Pinzón",
    "Vecinos queridos, les pido su ayuda con el corazón. En la inundación, la corriente arrastró todo",
])
def prueba_quejas_y_pedidos_de_ayuda_no_se_piden_ubicar(client, texto):
    assert subir(client, texto=texto).json()["destino"] == "guardada"
    # Con foto, el texto no la saca.
    assert subir(client, id_origen="wa:conFoto0123456789", foto=foto(), texto=texto, clasificacion='{"muestra": 0.9}').json()["destino"] == "ubicar"


def prueba_reconsiderar_devuelve_las_fotos_y_no_lo_retirado_a_mano():
    from io import StringIO

    from django.core.files.base import ContentFile
    from django.core.management import call_command

    from reportes import reglas

    def con_foto(texto, motivo):
        item = PorUbicar(visto_en=timezone.now(), texto=texto, clasificacion={"muestra": 0.7})
        item.foto.save("f.jpg", ContentFile(foto().read()), save=False)
        item.save()
        reglas.guardar_sin_ubicar(item, motivo)
        return item

    lluvia = con_foto("Santa Rosa full lluvia", "filtro: la foto es de la lluvia en general")
    a_mano = con_foto("Si Parte alta", "retirada por coordinación (Julián, 1-dic)")
    repetida = con_foto("Pasaje 4 inundado", "filtro: repetido de abc")
    texto = PorUbicar.objects.create(visto_en=timezone.now(), texto="Acaba de parar la lluvia en Santa Rosa")
    reglas.guardar_sin_ubicar(texto, "filtro: solo texto, sin un riesgo concreto")
    call_command("ubicar_depurar", "--reconsiderar", "--aplicar", stdout=StringIO())
    for item in (lluvia, a_mano, repetida, texto):
        item.refresh_from_db()
    assert lluvia.estado == EstadoUbicar.PENDIENTE
    assert a_mano.estado == repetida.estado == texto.estado == EstadoUbicar.DESCARTADO
