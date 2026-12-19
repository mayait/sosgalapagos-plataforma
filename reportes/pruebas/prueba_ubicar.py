# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Pruebas de «Ayúdanos a ubicar»: la regla de coincidencia, los puntos y lo que se ve."""
import re
from datetime import timedelta
from io import BytesIO

import pytest
from django.contrib.gis.geos import Point
from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image

from reportes import reglas
from reportes.models import Colaborador, EstadoUbicar, PorUbicar, Reporte

pytestmark = pytest.mark.django_db

AQUI = Point(-90.3145, -0.7435, srid=4326)
A_40_M = Point(-90.3145, -0.74386, srid=4326)   # unos 40 m al sur
A_300_M = Point(-90.3145, -0.7462, srid=4326)   # unos 300 m al sur


def jpeg():
    salida = BytesIO()
    Image.new("RGB", (400, 300), "steelblue").save(salida, "JPEG")
    return ContentFile(salida.getvalue(), name="foto.jpg")


def por_ubicar(**campos):
    item = PorUbicar(visto_en=campos.pop("visto_en", timezone.now() - timedelta(hours=1)), texto=campos.pop("texto", "Así está la calle"), **campos)
    item.foto.save("foto.jpg", jpeg(), save=False)
    item.save()
    return item


def prueba_una_sola_persona_no_basta():
    item = por_ubicar()
    r = reglas.proponer_ubicacion(item, AQUI, "h1", nombre="Gaviota")
    assert not r.aceptada and r.faltan == 1 and r.puntos == 1
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.PENDIENTE
    assert Colaborador.objects.get(huella="h1").nombre == "Gaviota"


def prueba_dos_personas_cerca_la_pasan_al_mapa():
    item = por_ubicar()
    reglas.proponer_ubicacion(item, AQUI, "h1")
    r = reglas.proponer_ubicacion(item, A_40_M, "h2")
    assert r.aceptada and r.reporte
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.UBICADO and item.reporte == r.reporte
    reporte = Reporte.objects.get(pk=r.reporte.pk)
    # El punto es el medio de las dos propuestas y lleva la hora del mensaje, no la de ahora.
    assert reporte.punto.y == pytest.approx((AQUI.y + A_40_M.y) / 2)
    assert reporte.visto_en == item.visto_en
    assert reporte.foto and reporte.nota == "Así está la calle"
    # Las dos ganan el premio y una foto ubicada.
    for h in ("h1", "h2"):
        c = Colaborador.objects.get(huella=h)
        assert c.ubicados == 1 and c.puntos == 1 + 5


def prueba_dos_personas_lejos_no_coinciden():
    item = por_ubicar()
    reglas.proponer_ubicacion(item, AQUI, "h1")
    r = reglas.proponer_ubicacion(item, A_300_M, "h2")
    assert not r.aceptada
    assert PorUbicar.objects.get(pk=item.pk).estado == EstadoUbicar.PENDIENTE


def prueba_la_misma_persona_dos_veces_no_cuenta_doble():
    item = por_ubicar()
    reglas.proponer_ubicacion(item, AQUI, "h1")
    r = reglas.proponer_ubicacion(item, A_40_M, "h1")  # corrige su propia propuesta
    assert not r.aceptada and r.puntos == 0
    assert item.ubicaciones.count() == 1
    assert Colaborador.objects.get(huella="h1").puntos == 1


def prueba_coordinacion_la_pasa_sola():
    item = por_ubicar()
    r = reglas.proponer_ubicacion(item, AQUI, "coord", de_coordinacion=True)
    assert r.aceptada
    assert Reporte.objects.get(pk=r.reporte.pk).punto.equals_exact(AQUI, 1e-9)


def prueba_ya_ubicada_no_acepta_mas():
    item = por_ubicar()
    reglas.proponer_ubicacion(item, AQUI, "coord", de_coordinacion=True)
    r = reglas.proponer_ubicacion(item, AQUI, "h9")
    assert r.error and not r.aceptada


def prueba_el_texto_de_quien_ayuda_oculta_los_numeros():
    item = por_ubicar()
    reglas.proponer_ubicacion(item, AQUI, "h1", texto="frente a la tienda, llamen al 0991234567")
    assert "0991234567" not in item.ubicaciones.get().texto


def prueba_la_linea_del_tiempo_dice_cuantas_esperan(client):
    por_ubicar()
    por_ubicar(estado=EstadoUbicar.REVISION)  # no cuenta: no es pública
    pagina = client.get("/riesgos/informe/").content.decode()
    assert "Ayúdanos a ubicar" in pagina
    assert 'href="/riesgos/ubicar/"' in pagina
    assert client.get("/riesgos/informe/").context["por_ubicar"] == 1


def prueba_la_lista_no_muestra_lo_que_esta_en_revision(client):
    visible = por_ubicar(texto="Se ve la quebrada")
    oculta = por_ubicar(texto="Foto con una cara", estado=EstadoUbicar.REVISION)
    pagina = client.get("/riesgos/ubicar/").content.decode()
    assert visible.id_publico in pagina and oculta.id_publico not in pagina
    assert client.get(f"/riesgos/ubicar/{oculta.id_publico}/").status_code == 404


def prueba_ubicar_desde_la_pagina(client):
    item = por_ubicar()
    assert client.get(f"/riesgos/ubicar/{item.id_publico}/").status_code == 200
    r = client.post(f"/riesgos/ubicar/{item.id_publico}/", {"lat": "-0.7435", "lon": "-90.3145", "nombre": "Piquero"})
    assert r.status_code == 201 and r.json()["faltan"] == 1
    otro = client.__class__()
    r = otro.post(f"/riesgos/ubicar/{item.id_publico}/", {"lat": "-0.74352", "lon": "-90.31452"})
    assert r.json()["aceptada"] and r.json()["enlace"].startswith("/riesgos/?r=")
    # Quien ayudó aparece en la tabla de quién ha ubicado más.
    assert "Piquero" in client.get("/riesgos/ubicar/").content.decode()


def prueba_ubicar_fuera_de_galapagos_no_vale(client):
    item = por_ubicar()
    assert client.post(f"/riesgos/ubicar/{item.id_publico}/", {"lat": "-2.19", "lon": "-79.88"}).status_code == 400


def prueba_coordinacion_aprueba_una_foto_en_revision():
    item = por_ubicar(estado=EstadoUbicar.REVISION, motivo_revision="persona en primer plano")
    reglas.aprobar_por_ubicar(item)
    assert PorUbicar.objects.get(pk=item.pk).estado == EstadoUbicar.PENDIENTE


def prueba_lo_viejo_deja_de_pedirse():
    por_ubicar(visto_en=timezone.now() - timedelta(days=30))
    assert PorUbicar.objects.publicos().count() == 0


def prueba_lo_publico_no_dice_de_donde_vino(client):
    """Privacidad: ni el origen, ni la huella, ni números largos en lo que se publica."""
    item = por_ubicar(texto="Calle inundada", id_origen="wa:abc123def456", huella="f" * 64,
                      clasificacion={"grupo": "no debería verse"})
    for url in ("/riesgos/ubicar/", f"/riesgos/ubicar/{item.id_publico}/", "/riesgos/informe/"):
        pagina = client.get(url).content.decode()
        assert "abc123def456" not in pagina and "f" * 64 not in pagina and "no debería verse" not in pagina
        texto_visible = re.sub(r"<script.*?</script>|<[^>]*>", " ", pagina, flags=re.S)
        assert not re.search(r"\d{7,}", texto_visible)


def prueba_una_foto_vieja_no_renueva_un_reporte_vivo():
    """Ubicar hoy una foto de hace cuatro días no dice que algo «sigue ahí»."""
    from reportes.models import TipoRiesgo

    vivo = reglas.crear_reporte(tipo=TipoRiesgo.objects.get(codigo="agua_via"), punto=AQUI, huella="vecino").reporte
    vence_antes = vivo.vence_en
    item = por_ubicar(visto_en=timezone.now() - timedelta(days=4))
    r = reglas.proponer_ubicacion(item, AQUI, "coord", de_coordinacion=True)
    assert r.reporte.pk != vivo.pk  # reporte propio, ya vencido: va a la línea del tiempo
    assert r.reporte.vence_en < timezone.now()
    vivo.refresh_from_db()
    assert vivo.vence_en == vence_antes and not vivo.confirmaciones.exists()


def prueba_una_foto_reciente_confirma_con_su_hora_sin_acortar():
    from reportes.models import TipoRiesgo

    tipo = TipoRiesgo.objects.get(codigo="agua_via")
    vivo = reglas.crear_reporte(tipo=tipo, punto=AQUI, huella="vecino").reporte
    vence_antes = vivo.vence_en
    r = reglas.crear_reporte(tipo=tipo, punto=A_40_M, huella="otro", visto_en=timezone.now() - timedelta(hours=2))
    assert r.duplicado and r.reporte.pk == vivo.pk
    vivo.refresh_from_db()
    assert vivo.vence_en == vence_antes  # se vio hace 2 horas: no alarga más allá de lo que ya tenía


# ── «Irrelevante» (Julián, 1-dic-2026) ──────────────────────────────────────
def irrelevante(client, item, ip="1.1.1.1"):
    return client.post(f"/riesgos/ubicar/{item.id_publico}/irrelevante/", headers={"CF-Connecting-IP": ip})


def prueba_una_persona_la_saca_de_la_cola_sin_borrarla(client):
    """Basta una marca (Julián, 18-dic-2026). Se guarda la marca y coordinación la devuelve."""
    from django.test import Client
    from reportes.models import Marca

    item = por_ubicar()
    r = irrelevante(client, item)
    assert r.status_code == 200 and r.json() == {"marcada": True, "aplicada": True, "faltan": 0}
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.DESCARTADO and item not in PorUbicar.objects.publicos()
    assert "1 persona" in item.motivo_revision and "1 personas" not in item.motivo_revision
    assert item.id_publico not in client.get("/riesgos/ubicar/").content.decode()
    assert PorUbicar.objects.filter(pk=item.pk).exists()  # nada se borra
    marca = Marca.objects.get()
    assert marca.aplicada and marca.huella and marca.red and "1.1.1.1" not in marca.red  # la IP nunca en claro
    # Coordinación la devuelve; las marcas viejas ya no cuentan, pero una marca nueva la vuelve a sacar.
    assert reglas.devolver_a_la_cola(item)
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.PENDIENTE and not Marca.objects.filter(vigente=True).exists()
    assert irrelevante(Client(), item, ip="10.0.0.9").json()["aplicada"]
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.DESCARTADO


def prueba_con_umbral_mayor_cuenta_personas_y_redes(client, settings):
    """Si se vuelve a subir MARCAS_IRRELEVANTE, una persona sola no basta y una red cuenta como mucho MARCAS_POR_RED."""
    from django.test import Client

    settings.MARCAS_IRRELEVANTE = 3
    item = por_ubicar()
    assert irrelevante(client, item).json() == {"marcada": True, "aplicada": False, "faltan": 2}
    irrelevante(client, item)  # la misma persona otra vez no suma
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.PENDIENTE
    otro = por_ubicar()
    for _ in range(5):
        irrelevante(Client(), otro, ip="200.1.1.1")  # cinco teléfonos detrás de la misma IP
    otro.refresh_from_db()
    assert otro.estado == EstadoUbicar.PENDIENTE  # cuentan como mucho MARCAS_POR_RED (2) de 3


def prueba_coordinacion_la_saca_con_una_marca(client, django_user_model):
    jefa = django_user_model.objects.create_user("jefa", password="x", is_staff=True)
    client.force_login(jefa)
    item = por_ubicar()
    assert irrelevante(client, item).json()["aplicada"]
    item.refresh_from_db()
    assert item.estado == EstadoUbicar.DESCARTADO and "coordinación" in item.motivo_revision


def prueba_marcar_pide_csrf():
    from django.test import Client

    item = por_ubicar()
    assert Client(enforce_csrf_checks=True).post(f"/riesgos/ubicar/{item.id_publico}/irrelevante/").status_code == 403


def prueba_hay_tope_por_hora(client, settings):
    settings.LIMITE_MARCAS_HORA = 2
    for _ in range(2):
        irrelevante(client, por_ubicar())
    assert irrelevante(client, por_ubicar()).status_code == 429


def prueba_la_lista_lleva_el_boton(client):
    item = por_ubicar()
    pagina = client.get("/riesgos/ubicar/").content.decode()
    assert f'data-irrelevante="/riesgos/ubicar/{item.id_publico}/irrelevante/"' in pagina and ">Irrelevante</button>" in pagina


def prueba_la_frase_no_dice_fotos_si_hay_avisos_sin_foto():
    por_ubicar()
    PorUbicar.objects.create(visto_en=timezone.now(), texto="Se desbordó la quebrada frente a la escuela")
    assert reglas.cuenta_por_ubicar()["frase"] == "Una foto y un aviso sin foto esperan"
