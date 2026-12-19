# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Reglas de vida del reporte. Aquí está toda la lógica; las vistas y la API solo llaman.

1. vence_en = visto_en + plazo del tipo.
2. «Sigue ahí» renueva el plazo desde ese momento.
3. «Ya bajó»: la primera pasa el reporte a «bajando»; la segunda, desde otro
   dispositivo, lo cierra.
4. Un reporte nuevo del mismo tipo a menos de 50 m de uno vivo se guarda como
   confirmación «sigue ahí» del existente. Uno visto hace más de su plazo, no: entra
   propio y ya vencido (solo a la línea del tiempo).
5. Un reporte cerrado nunca se borra: queda en el archivo.
6. «Ayúdanos a ubicar» solo pide ubicar lo que revela un riesgo o mejora el mapa (vale_ubicar):
   una foto que muestra la emergencia, o un texto sin foto muy relevante. Lo demás se guarda.
7. «Ayúdanos a ubicar»: una foto sin lugar pasa al mapa cuando dos personas distintas la
   ubican a menos de 100 m entre sí (en el punto medio de las que coinciden), o en cuanto
   la ubica alguien de coordinación. Ver proponer_ubicacion.

Los umbrales están en plataforma/ajustes.py y son preliminares.
"""
import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.gis.measure import D
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import (
    Colaborador, Confirmacion, Estado, EstadoUbicar, Fuente, Marca, MotivoCierre, PorUbicar, Reporte, TipoConfirmacion, TipoMarca,
    TipoRiesgo, Ubicacion,
)


def calcular_vence(visto_en, plazo_horas):
    return visto_en + timedelta(hours=plazo_horas)


def huella_de(identificador):
    """Huella anónima: resumen con clave del identificador aleatorio del dispositivo.

    El identificador lo crea el servidor en una cookie. No se toma ninguna
    característica del navegador ni del teléfono.
    """
    return hmac.new(settings.SECRET_KEY.encode(), identificador.encode(), hashlib.sha256).hexdigest()


@dataclass
class Resultado:
    reporte: Reporte
    duplicado: bool = False  # True si se guardó como confirmación de uno existente
    puntos: int = 0  # los que ganó quien reporta con este aviso
    colaborador: Colaborador | None = None


# ── Puntos: publicar suma ────────────────────────────────────────────────────
def colaborador_de(huella):
    return Colaborador.objects.filter(huella=huella).first() if huella else None


def sumar_puntos(huella, puntos, nombre="", aviso=False):
    """Suma puntos a quien reporta y, si dio un nombre o apodo, lo guarda. Devuelve los puntos sumados."""
    if not huella:
        return 0
    from django.db.models import F

    colaborador, _ = Colaborador.objects.get_or_create(huella=huella)
    nombre = limpiar_nombre(nombre)
    cambios = {"puntos": F("puntos") + puntos}
    if aviso:
        cambios["avisos"] = F("avisos") + 1
    if nombre:
        cambios["nombre"] = nombre
    Colaborador.objects.filter(pk=colaborador.pk).update(**cambios)
    return puntos


def limpiar_nombre(nombre):
    """Un nombre o apodo corto, sin teléfonos ni correos: es lo único que se ve en la tabla."""
    import re

    nombre = re.sub(r"\s+", " ", (nombre or "").strip())[:40]
    if re.search(r"\d{6,}|@|https?:", nombre):
        return ""
    return nombre


def tabla_de_puntos(limite=50):
    # Todos los que suman puntos: con su apodo o, si no eligieron uno (o se ocultó), como «Vecino».
    return Colaborador.objects.filter(puntos__gt=0)[:limite]


def tabla_de_ubicadores(limite=20):
    """Quién ha ubicado más fotos que pasaron al mapa. Solo el nombre o apodo que cada persona eligió."""
    return Colaborador.objects.filter(visible=True, ubicados__gt=0).exclude(nombre="").order_by("-ubicados", "creado_en")[:limite]


def buscar_duplicado(tipo, punto, ahora=None):
    return (
        Reporte.objects.vivos(ahora)
        .filter(tipo=tipo, punto__distance_lte=(punto, D(m=settings.DUPLICADO_METROS)))
        .order_by("-visto_en")
        .first()
    )


# Siete o más dígitos seguidos (con espacios, puntos o guiones): un teléfono o una cédula.
NUMERO_PERSONAL = re.compile(r"\+?\d(?:[\s.\-]?\d){6,}")


def ocultar_numeros(texto):
    """Lo que la gente escribe se publica al instante; los teléfonos y cédulas no."""
    return NUMERO_PERSONAL.sub("[número oculto]", texto or "")


# ── Qué vale la pena pedir ubicar ────────────────────────────────────────────
# Decisión de Julián (1-dic-2026): «Solo ayúdanos a ubicar cosas con foto, o muy relevantes».
# Un texto sin foto entra solo si nombra un riesgo concreto y un lugar que se puede ubicar.
# Ante la duda, no entra: se guarda sin pedirlo al público (descartada, con «guardada» en la clasificación).
RIESGO = re.compile(
    r"inund|anega|desbord|encanad|(?<![a-z])canada|quebrada|correntad|crecid|torrent|"
    r"derrumb|desliz|deslave|socav|hundi|grieta|colaps|se cayo|caid[oa]s?(?![a-z])|"
    r"(?<![a-z])danad|(?<![a-z])danos?(?![a-z])|destrui|destroz|se llevo|arrastr|"
    r"via (cerrada|cortada|bloqueada)|cortad[oa]|bloquead|no se puede pasar|no hay paso|intransitable|"
    r"cable|poste|agua (en|hasta|por|llega|entra|sube|corre|baja)|lodo|"
    r"alcantarill|desague|cuneta|socavon|achique|evacu|refugio|acopio"
)
# Un lugar que se puede buscar en el mapa (además de un barrio del diccionario, que da la pista).
LUGAR = re.compile(
    r"(?<![a-z])(calle|av\.?|avenida|sector|barrio|esquina|frente a|junto a|cerca de|al lado de|detras de|"
    r"via a|camino a|puente|escuela|colegio|parque|muelle|mercado|terminal|iglesia|cancha|hospital|"
    r"callejon|pasaje|farmacia|almacen|tienda|hotel|restaurante|panaderia|gasolinera|subcentro|"
    r"encanada (de|del)|quebrada (de|del)|cascada|entrada (de|a|al))(?![a-z])"
)
# Lo que dice que ya pasó o que está bien no se pide ubicar, aunque nombre una quebrada.
CALMA = re.compile(r"tranquil|cero nervio|no se (ponga|pongan|preocupe)|ya (bajo|paso|no hay|esta desviad)|todo bien|\?")
# Solo para los textos SIN foto: un pedido, una oferta o un trámite («tengo ropa para regalar», «si
# alguien tiene contactos») no es un riesgo en un lugar. Con foto, el texto no saca nada.
PEDIDO = re.compile(r"regal|(?<![a-z])don(o|amos|ar|acion)|vend|arriend|alquil|contacto|dirigente|alguien (tiene|sabe|conoce|que)|"
                    r"se perdio|extraviad|perdid[oa]|simulad|busco|buscamos|necesit|informacion|numero")
# Solo para los textos SIN foto: quejas por el servicio de agua o pedidos de ayuda personal importan,
# pero no son un punto de riesgo que ubicar. Pesan más que las palabras de riesgo.
SERVICIO = re.compile(r"no (dan|hay|tenemos|llega el) agua|corte(n)? (el|de) agua|sin agua|gota de agua|tanquero|"
                      r"les pido|pido (su|de) ayuda|nos ayuden|ayudenos|ayudame|votar|bono")
MUESTRA_MINIMA = 0.3   # por debajo, la foto claramente no muestra nada que ubicar (pregunta «muestra»), PRELIMINAR
RIESGO_MINIMO = 0.6    # el texto sin foto es muy relevante (pregunta «riesgo» de la ingesta), PRELIMINAR


def _sin_tildes(texto):
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", (texto or "").lower()) if unicodedata.category(c) != "Mn")


def revela_riesgo(texto):
    """Un texto que nombra un riesgo concreto (agua, quebrada, derrumbe, vía cortada, daño…) y no dice que ya pasó."""
    t = _sin_tildes(texto)
    return bool(RIESGO.search(t)) and not CALMA.search(t)


def vale_ubicar(*, texto, tiene_foto, clasificacion=None, pista=None):
    """(vale, motivo): si se le pide al público que lo ubique.

    - Con foto: entra por defecto (Julián, 1-dic-2026: «casi todos los que tenían foto sí eran
      relevantes»), aunque el texto sea vago o no haya texto. Solo queda fuera si el clasificador ve
      claramente que no hay nada que ubicar (muestra < MUESTRA_MINIMA). La privacidad (caras,
      menores, documentos) va a revisión, como siempre. Ante la duda con foto, entra.
    - Sin foto: solo si el texto es muy relevante: nombra un riesgo concreto y un lugar que se puede
      ubicar (un barrio conocido o una calle, un puente, una escuela…). Si el clasificador dio la
      probabilidad de riesgo, además tiene que pasar RIESGO_MINIMO.
    """
    clasificacion = clasificacion or {}
    if tiene_foto:
        muestra = clasificacion.get("muestra")
        if isinstance(muestra, (int, float)) and muestra < MUESTRA_MINIMA:
            return False, "la foto no muestra un riesgo"
        return True, ""
    t = _sin_tildes(texto)
    if len(t) < 15 or not revela_riesgo(t) or SERVICIO.search(t) or PEDIDO.search(t):
        return False, "solo texto, sin un riesgo concreto"
    if not (pista or LUGAR.search(t)):
        return False, "solo texto, sin un lugar que se pueda ubicar"
    riesgo = clasificacion.get("riesgo")
    if isinstance(riesgo, (int, float)) and riesgo < RIESGO_MINIMO:
        return False, "solo texto, poco relevante según el clasificador"
    return True, ""


def repetidos(items, minutos=30):
    """[(repetido, original)]: el mismo texto de la misma ráfaga subido varias veces (una foto por mensaje).

    Se pide ubicar uno solo: el primero. Solo cuenta un texto con al menos 10 letras.
    """
    vistos, salida = {}, []
    for item in sorted(items, key=lambda i: i.visto_en):
        clave = " ".join(_sin_tildes(item.texto).split())
        if len(clave) < 10:
            continue
        original = vistos.get(clave)
        if original and (item.visto_en - original.visto_en) <= timedelta(minutes=minutos):
            salida.append((item, original))
        else:
            vistos[clave] = item
    return salida


def guardar_sin_ubicar(item, motivo):
    """Saca un elemento de la cola pública sin borrar nada; devolver_a_la_cola lo deshace."""
    if item.estado not in (EstadoUbicar.PENDIENTE, EstadoUbicar.REVISION):
        return False
    item.clasificacion = {**(item.clasificacion or {}), "guardada": True, "estado_anterior": item.estado}
    item.estado, item.motivo_revision = EstadoUbicar.DESCARTADO, (motivo or "no revela riesgo ni mejora el mapa")[:200]
    item.save(update_fields=["estado", "motivo_revision", "clasificacion"])
    return True


def devolver_a_la_cola(item):
    """Deshace guardar_sin_ubicar: vuelve al estado que tenía (pendiente o en revisión)."""
    clasificacion = dict(item.clasificacion or {})
    if item.estado != EstadoUbicar.DESCARTADO or not clasificacion.pop("guardada", False):
        return False  # una foto repetida o descartada a mano no se devuelve por aquí
    anterior = clasificacion.pop("estado_anterior", None) or EstadoUbicar.PENDIENTE
    item.estado, item.motivo_revision, item.clasificacion = anterior, "", clasificacion
    item.save(update_fields=["estado", "motivo_revision", "clasificacion"])
    # Las marcas «Irrelevante» de antes ya no cuentan: coordinación decidió que sí vale.
    item.marcas.filter(tipo=TipoMarca.IRRELEVANTE).update(vigente=False)
    return True


@transaction.atomic
def crear_reporte(*, tipo, punto, huella, fuente=Fuente.VECINO, visto_en=None, ahora=None, vence_en=None, nombre_autor="",
                  reenvio_posible=False, **campos):
    """Crea un reporte o, si ya hay uno igual muy cerca, lo confirma.

    Los reportes de vecinos y de WhatsApp entran «por verificar», con la foto y la nota
    ya publicadas (los números largos de la nota se ocultan). Los de coordinación e
    instituciones entran confirmados.
    """
    ahora = ahora or timezone.now()
    visto_en = visto_en or ahora
    # El mismo envío que llega dos veces: el teléfono cortó la espera (señal débil) y lo mandó otra
    # vez desde su cola, pero el servidor ya lo había recibido. Se reconoce por el tipo, el lugar y la
    # hora exacta en que se vio (la pone el teléfono, al milisegundo), no por la huella: la primera vez
    # la galleta llega en la respuesta que se perdió. No suma puntos ni cuenta como «sigue ahí».
    # Solo para el formulario (reenvio_posible): WhatsApp y «Ayúdanos a ubicar» pueden traer varias
    # fotos de un mismo mensaje, con la misma hora, y cada una es un reporte.
    if reenvio_posible and fuente == Fuente.VECINO:
        mismo = (
            Reporte.objects.filter(tipo=tipo, fuente=fuente, visto_en=visto_en,
                                   punto__distance_lte=(punto, D(m=settings.DUPLICADO_METROS)))
            .order_by("pk")
            .first()
        )
        if mismo:
            return Resultado(mismo, duplicado=True, puntos=0, colaborador=colaborador_de(huella))
    # Una foto vieja (que llega tarde de un grupo o que la comunidad ubica días después) no dice
    # que algo «sigue ahí»: si su plazo ya pasó, entra como reporte propio, ya vencido, a la
    # línea del tiempo, y no renueva ningún reporte vivo.
    vieja = calcular_vence(visto_en, tipo.plazo_horas) <= ahora
    existente = None if vieja else buscar_duplicado(tipo, punto, ahora)
    if existente:
        confirmar(existente, TipoConfirmacion.SIGUE_AHI, huella, ahora=min(visto_en, ahora))
        puntos = sumar_puntos(huella, settings.PUNTOS["confirmacion"], nombre=nombre_autor)
        foto = campos.get("foto")
        if foto and not existente.foto:
            # La foto nueva completa al reporte original; sigue oculta hasta que la vean.
            existente.foto = foto
            existente.save(update_fields=["foto"])
        return Resultado(existente, duplicado=True, puntos=puntos, colaborador=colaborador_de(huella))

    de_confianza = fuente in (Fuente.COORDINADOR, Fuente.INSTITUCION)
    if not de_confianza and campos.get("nota"):
        campos["nota"] = ocultar_numeros(campos["nota"])
    reporte = Reporte(
        tipo=tipo,
        punto=punto,
        huella=huella,
        fuente=fuente,
        visto_en=visto_en,
        # Coordinación puede fijar el vencimiento (un centro de acopio dura más que su plazo por defecto).
        vence_en=vence_en or calcular_vence(visto_en, tipo.plazo_horas),
        estado=Estado.CONFIRMADO if de_confianza else Estado.POR_VERIFICAR,
        # Todo se publica al instante (decisión de Julián, 23-nov-2026); coordinación oculta o corrige después.
        contenido_visible=True,
        **campos,
    )
    puntos = settings.PUNTOS["reporte"] + (settings.PUNTOS["foto"] if campos.get("foto") else 0)
    sumar_puntos(huella, puntos, nombre=nombre_autor, aviso=True)
    reporte.autor = colaborador_de(huella)
    reporte.save()
    if de_confianza and tipo.clase == "riesgo":
        from .tareas import avisar_reporte  # aquí, para no importar en círculo

        transaction.on_commit(lambda: avisar_reporte.enqueue(reporte.pk))
    return Resultado(reporte, puntos=puntos, colaborador=reporte.autor)


@transaction.atomic
def confirmar(reporte, tipo, huella, ahora=None):
    """Registra «sigue ahí» o «ya bajó» y aplica sus efectos. Devuelve el reporte."""
    ahora = ahora or timezone.now()
    reporte = Reporte.objects.select_for_update().get(pk=reporte.pk)
    if reporte.estado == Estado.CERRADO or reporte.fuente == Fuente.ANTERIOR:
        return reporte  # el historial de la coordinación anterior no se renueva: nunca vuelve al mapa
    Confirmacion.objects.create(reporte=reporte, tipo=tipo, huella=huella, fecha=ahora)

    if tipo == TipoConfirmacion.SIGUE_AHI:
        # Renueva desde que se vio, sin acortar nunca lo que ya tenía.
        reporte.vence_en = max(reporte.vence_en, calcular_vence(ahora, reporte.tipo.plazo_horas))
        if reporte.estado == Estado.BAJANDO:
            # Alguien lo volvió a ver: los «ya bajó» anteriores dejan de contar.
            reporte.estado = Estado.CONFIRMADO
        reporte.save(update_fields=["vence_en", "estado"])
        return reporte

    if reporte.fuente in (Fuente.COORDINADOR, Fuente.INSTITUCION, Fuente.COMUNITARIO):
        # Un refugio o un punto que puso coordinación, una institución o el informe de un barrio (las encañadas
        # obstruidas de Tomás de Berlanga) no lo quitan dos vecinos: su «ya no está» queda registrado y
        # coordinación decide en el admin.
        return reporte

    desde = (
        reporte.confirmaciones.filter(tipo=TipoConfirmacion.SIGUE_AHI).values_list("fecha", flat=True).first()
    )
    ya_bajo = reporte.confirmaciones.filter(tipo=TipoConfirmacion.YA_BAJO)
    if desde:
        ya_bajo = ya_bajo.filter(fecha__gt=desde)
    dispositivos = ya_bajo.values("huella").distinct().count()
    if dispositivos >= settings.YA_BAJO_PARA_CERRAR:
        cerrar(reporte, MotivoCierre.YA_BAJO, ahora)
    else:
        reporte.estado = Estado.BAJANDO
        reporte.save(update_fields=["estado"])
    return reporte


def cerrar(reporte, motivo, ahora=None):
    reporte.estado = Estado.CERRADO
    reporte.motivo_cierre = motivo
    reporte.cerrado_en = ahora or timezone.now()
    reporte.save(update_fields=["estado", "motivo_cierre", "cerrado_en"])
    return reporte


def cerrar_vencidos(ahora=None):
    """Marca como cerrados los reportes cuyo plazo pasó. Devuelve cuántos cerró.

    Es solo el trámite: el mapa ya dejó de mostrarlos por el filtro de vivos().
    La hora de cierre que se guarda es la del vencimiento, no la de esta corrida.
    """
    ahora = ahora or timezone.now()
    vencidos = Reporte.objects.exclude(estado=Estado.CERRADO).filter(vence_en__lte=ahora)
    cerrados = 0
    for reporte in vencidos:
        cerrar(reporte, MotivoCierre.VENCIO, reporte.vence_en)
        cerrados += 1
    return cerrados


def gravedad_sugerida(profundidad):
    """Gravedad que el formulario propone según la profundidad. La persona puede cambiarla.

    «Peligro de vida» nunca se propone solo: lo elige quien reporta.
    """
    from .models import Gravedad, Profundidad

    if profundidad in (Profundidad.RODILLA, Profundidad.CINTURA, Profundidad.PUERTA_AUTO):
        return Gravedad.NO_PASAR
    return Gravedad.CUIDADO


# ── «Ayúdanos a ubicar» ──────────────────────────────────────────────────────
@dataclass
class ResultadoUbicar:
    aceptada: bool = False          # la foto pasó al mapa con esta propuesta
    reporte: Reporte | None = None
    puntos: int = 0                 # los que ganó quien propuso, contando el premio si se aceptó
    coinciden: int = 1              # cuántas personas (con esta) la ponen en el mismo lugar
    faltan: int = 0                 # cuántas más hacen falta para que pase al mapa
    error: str = ""


def _centro(puntos):
    from django.contrib.gis.geos import Point

    return Point(sum(p.x for p in puntos) / len(puntos), sum(p.y for p in puntos) / len(puntos), srid=4326)


def _metros(a, b):
    """Distancia aproximada en metros entre dos puntos cercanos (latitud de Galápagos ≈ 0)."""
    import math

    dx = (a.x - b.x) * 111320 * math.cos(math.radians((a.y + b.y) / 2))
    dy = (a.y - b.y) * 110540
    return math.hypot(dx, dy)


@transaction.atomic
def proponer_ubicacion(por_ubicar, punto, huella, *, texto="", nombre="", de_coordinacion=False, ahora=None):
    """Guarda dónde cree una persona que se tomó la foto y, si coincide con otra, la pasa al mapa.

    Regla (preliminar, umbrales en los ajustes):
    - Cada persona (huella) tiene una sola propuesta por foto; si vuelve a marcar, se corrige la suya.
    - Pasa al mapa cuando UBICAR_COINCIDENCIAS personas distintas la ponen a menos de UBICAR_METROS
      de esta propuesta. El punto es el medio de las que coinciden.
    - Una propuesta de coordinación (sesión del admin) la pasa al mapa sola, en su punto.
    - Proponer da PUNTOS["ubicar"]; si la foto pasa al mapa, cada persona que coincidió gana
      además PUNTOS["ubicar_acertada"] y una foto ubicada en la tabla. Así no se ganan puntos
      marcando al azar.
    """
    ahora = ahora or timezone.now()
    item = PorUbicar.objects.select_for_update().get(pk=por_ubicar.pk)
    if item.estado != EstadoUbicar.PENDIENTE:
        return ResultadoUbicar(error="Esta foto ya no necesita que la ubiquen. Gracias.")
    if not huella:
        return ResultadoUbicar(error="No pudimos reconocer este teléfono. Recarga la página y vuelve a intentarlo.")
    texto = ocultar_numeros((texto or "").strip())[:280]
    propuesta, nueva = Ubicacion.objects.update_or_create(
        por_ubicar=item, huella=huella, defaults={"punto": punto, "texto": texto, "de_coordinacion": de_coordinacion}
    )
    puntos = sumar_puntos(huella, settings.PUNTOS["ubicar"] if nueva else 0, nombre=nombre)
    propuesta.autor = colaborador_de(huella)
    propuesta.save(update_fields=["autor"])

    cerca = [u for u in item.ubicaciones.all() if _metros(u.punto, punto) <= settings.UBICAR_METROS]
    personas = {u.huella for u in cerca}
    if not de_coordinacion and len(personas) < settings.UBICAR_COINCIDENCIAS:
        return ResultadoUbicar(puntos=puntos, coinciden=len(personas), faltan=settings.UBICAR_COINCIDENCIAS - len(personas))

    acertadas = [propuesta] if de_coordinacion else cerca
    reporte = _aceptar(item, acertadas, punto if de_coordinacion else _centro([u.punto for u in cerca]), ahora)
    premio = settings.PUNTOS["ubicar_acertada"]
    for u in acertadas:
        sumar_puntos(u.huella, premio)
        Colaborador.objects.filter(huella=u.huella).update(ubicados=F("ubicados") + 1)
    Ubicacion.objects.filter(pk__in=[u.pk for u in acertadas]).update(acertada=True)
    return ResultadoUbicar(aceptada=True, reporte=reporte, puntos=puntos + premio, coinciden=len(personas))


def _aceptar(item, acertadas, punto, ahora):
    """Convierte la foto ubicada en un reporte por el camino de siempre (duplicados incluidos)."""
    from django.core.files.base import ContentFile

    from zonas.models import zona_de

    tipo = item.tipo or TipoRiesgo.objects.filter(codigo=settings.UBICAR_TIPO_POR_DEFECTO).first()
    precision = max([round(_metros(u.punto, punto)) for u in acertadas] + [10])
    foto = None
    if item.foto:
        item.foto.open("rb")
        foto = ContentFile(item.foto.read(), name="foto.jpg")
        item.foto.close()
    resultado = crear_reporte(
        tipo=tipo,
        punto=punto,
        huella=item.huella or f"ubicar:{item.id_publico}",
        fuente=Fuente.WHATSAPP,
        visto_en=item.visto_en,
        ahora=ahora,
        foto=foto,
        nota=item.texto,
        precision_m=precision,
        zona=zona_de(punto),
    )
    item.estado, item.reporte = EstadoUbicar.UBICADO, resultado.reporte
    item.save(update_fields=["estado", "reporte"])
    return resultado.reporte


def aprobar_por_ubicar(item):
    """Coordinación revisó la foto y puede verse: pasa a la lista o, si ya tenía punto, a su reporte."""
    if item.estado != EstadoUbicar.REVISION:
        return item
    if item.reporte_id:
        reporte = item.reporte
        if item.foto and not reporte.foto:
            from django.core.files.base import ContentFile

            item.foto.open("rb")
            reporte.foto.save("foto.jpg", ContentFile(item.foto.read()), save=False)
            item.foto.close()
            reporte.save(update_fields=["foto"])
        item.estado = EstadoUbicar.UBICADO
    else:
        item.estado = EstadoUbicar.PENDIENTE
    item.motivo_revision = ""
    item.save(update_fields=["estado", "motivo_revision"])
    return item


# ── Marcas: «Irrelevante» y «otra ubicación» (cola y puntos del mapa) ───────
# Una sola mecánica para «Ayúdanos a ubicar» y para los puntos del mapa. Una persona anónima nunca
# cambia nada para todos: cuenta coordinación (sesión del admin) o el acuerdo de varias personas.
# Nada se borra ni se pisa: las marcas quedan, y cada cambio se deshace desde el admin.
def huella_de_red(ip):
    """Resumen con clave de la IP, recortado: no permite volver a la IP. Solo para topes por red."""
    if not ip:
        return ""
    return hmac.new(settings.SECRET_KEY.encode(), f"red:{ip}".encode(), hashlib.sha256).hexdigest()[:16]


def personas_que_cuentan(marcas):
    """Teléfonos distintos, contando como mucho MARCAS_POR_RED de una misma red."""
    por_red, personas = {}, set()
    for m in marcas:
        if m.huella in personas:
            continue
        if m.red:
            if por_red.get(m.red, 0) >= settings.MARCAS_POR_RED:
                continue
            por_red[m.red] = por_red.get(m.red, 0) + 1
        personas.add(m.huella)
    return personas


@dataclass
class ResultadoMarca:
    aplicada: bool = False   # con esta marca el cambio se hizo para todos
    ya: bool = False         # esta persona ya lo había marcado
    faltan: int = 0
    error: str = ""
    revisa_coordinacion: bool = False  # un punto de coordinación o de una institución: lo decide coordinación


def _demasiadas(huella, red, ahora):
    recientes = Marca.objects.filter(creada_en__gt=ahora - timedelta(hours=1))
    return recientes.filter(huella=huella).count() >= settings.LIMITE_MARCAS_HORA or (
        bool(red) and recientes.filter(red=red).count() >= settings.LIMITE_MARCAS_RED_HORA
    )


ERROR_TOPE = "Ya marcaste muchas en la última hora. Gracias. Puedes seguir en un rato."
ERROR_TELEFONO = "No pudimos reconocer este teléfono. Recarga la página y vuelve a intentarlo."


def _solo_coordinacion(reporte):
    """Los puntos que publicó coordinación o una institución no los cambia el acuerdo anónimo: se anota y los revisa coordinación."""
    return reporte is not None and reporte.fuente in (Fuente.COORDINADOR, Fuente.INSTITUCION)


@transaction.atomic
def marcar_irrelevante(*, huella, red="", de_coordinacion=False, por_ubicar=None, reporte=None, ahora=None):
    """Alguien dice que un elemento no revela un riesgo ni mejora el mapa.

    Nunca borra: guarda la marca. Sale de la cola (guardar_sin_ubicar) o del mapa (Reporte.irrelevante)
    cuando lo marca coordinación o MARCAS_IRRELEVANTE teléfonos distintos (hoy, uno solo; de una misma
    red cuentan como mucho MARCAS_POR_RED). Se deshace desde el admin; al deshacer, las marcas dejan de contar.
    """
    ahora = ahora or timezone.now()
    if not huella:
        return ResultadoMarca(error=ERROR_TELEFONO)
    if por_ubicar is not None:
        objeto = PorUbicar.objects.select_for_update().get(pk=por_ubicar.pk)
        if objeto.estado != EstadoUbicar.PENDIENTE:
            return ResultadoMarca(ya=True)
        filtro = {"por_ubicar": objeto}
    else:
        objeto = Reporte.objects.select_for_update().get(pk=reporte.pk)
        if objeto.irrelevante:
            return ResultadoMarca(ya=True)
        filtro = {"reporte": objeto}
    if not de_coordinacion and _demasiadas(huella, red, ahora):
        return ResultadoMarca(error=ERROR_TOPE)
    marca, nueva = Marca.objects.get_or_create(
        **filtro, tipo=TipoMarca.IRRELEVANTE, huella=huella, vigente=True, defaults={"red": red, "de_coordinacion": de_coordinacion}
    )
    marcas = list(Marca.objects.filter(**filtro, tipo=TipoMarca.IRRELEVANTE, vigente=True).order_by("creada_en"))
    personas = personas_que_cuentan(marcas)
    solo_coordinacion = _solo_coordinacion(reporte)
    if not (de_coordinacion or (not solo_coordinacion and len(personas) >= settings.MARCAS_IRRELEVANTE)):
        faltan = 0 if solo_coordinacion else settings.MARCAS_IRRELEVANTE - len(personas)
        return ResultadoMarca(ya=not nueva, faltan=faltan, revisa_coordinacion=solo_coordinacion)
    motivo = "marcada «Irrelevante» por coordinación" if de_coordinacion else (
        f"marcada «Irrelevante» por {len(personas)} persona{'s' if len(personas) != 1 else ''}"
    )
    if por_ubicar is not None:
        guardar_sin_ubicar(objeto, motivo)
    else:
        objeto.irrelevante = True
        objeto.save(update_fields=["irrelevante"])
    contadas = [marca.pk] if de_coordinacion else [m.pk for m in marcas if m.huella in personas]
    Marca.objects.filter(pk__in=contadas).update(aplicada=True)
    return ResultadoMarca(aplicada=True, ya=not nueva)


def devolver_al_mapa(reporte):
    """Deshace «Irrelevante» en un punto del mapa. Las marcas de antes dejan de contar."""
    if not reporte.irrelevante:
        return False
    reporte.irrelevante = False
    reporte.save(update_fields=["irrelevante"])
    reporte.marcas.filter(tipo=TipoMarca.IRRELEVANTE).update(vigente=False)
    return True


def _mover(reporte, punto):
    from zonas.models import zona_de

    if reporte.punto_original is None:
        reporte.punto_original = reporte.punto  # el original nunca se pisa
    reporte.punto = punto
    reporte.zona = zona_de(punto)
    reporte.save(update_fields=["punto", "punto_original", "zona"])


@transaction.atomic
def proponer_otro_lugar(reporte, punto, *, huella, red="", de_coordinacion=False, ahora=None):
    """Alguien dice que un punto del mapa está en otro lugar y lo pone donde de verdad fue.

    - Coordinación: se mueve al momento.
    - Cualquiera: queda como propuesta (una por teléfono; si vuelve a marcar, se corrige la suya).
      El punto se mueve cuando CORREGIR_COINCIDENCIAS teléfonos distintos (de una misma red cuentan
      como mucho MARCAS_POR_RED) lo ponen a menos de CORREGIR_METROS de esta propuesta. Queda en el
      medio de las que coinciden. Los puntos de coordinación o de una institución solo los mueve
      coordinación.
    - El punto con que llegó queda en punto_original y se restaura desde el admin.
    """
    ahora = ahora or timezone.now()
    if not huella:
        return ResultadoMarca(error=ERROR_TELEFONO)
    reporte = Reporte.objects.select_for_update().get(pk=reporte.pk)
    if not de_coordinacion and _demasiadas(huella, red, ahora):
        return ResultadoMarca(error=ERROR_TOPE)
    marca, nueva = Marca.objects.update_or_create(
        reporte=reporte, tipo=TipoMarca.UBICACION, huella=huella, vigente=True,
        defaults={"punto": punto, "red": red, "de_coordinacion": de_coordinacion},
    )
    if de_coordinacion:
        _mover(reporte, punto)
        Marca.objects.filter(pk=marca.pk).update(aplicada=True)
        reporte.marcas.filter(tipo=TipoMarca.UBICACION, vigente=True).update(vigente=False)
        return ResultadoMarca(aplicada=True)
    if _solo_coordinacion(reporte):
        return ResultadoMarca(ya=not nueva, revisa_coordinacion=True)
    cerca = [m for m in reporte.marcas.filter(tipo=TipoMarca.UBICACION, vigente=True).order_by("creada_en")
             if m.punto and _metros(m.punto, punto) <= settings.CORREGIR_METROS]
    personas = personas_que_cuentan(cerca)
    if len(personas) < settings.CORREGIR_COINCIDENCIAS:
        return ResultadoMarca(ya=not nueva, faltan=settings.CORREGIR_COINCIDENCIAS - len(personas))
    contadas = [m for m in cerca if m.huella in personas]
    _mover(reporte, _centro([m.punto for m in contadas]))
    Marca.objects.filter(pk__in=[m.pk for m in contadas]).update(aplicada=True)
    # Para otro cambio hace falta un acuerdo nuevo.
    reporte.marcas.filter(tipo=TipoMarca.UBICACION, vigente=True).update(vigente=False)
    return ResultadoMarca(aplicada=True, ya=not nueva)


def volver_al_punto_original(reporte):
    """Deshace las correcciones de ubicación: el punto vuelve a donde llegó. Las marcas quedan de historial."""
    if reporte.punto_original is None:
        return False
    from zonas.models import zona_de

    reporte.punto, reporte.punto_original = reporte.punto_original, None
    reporte.zona = zona_de(reporte.punto)
    reporte.save(update_fields=["punto", "punto_original", "zona"])
    reporte.marcas.filter(tipo=TipoMarca.UBICACION).update(vigente=False)
    return True


def cuenta_por_ubicar():
    """Cuántos esperan su lugar en «Ayúdanos a ubicar», separando fotos de avisos sin foto.

    `frase` es lo que se lee en la portada, la línea del tiempo y la lista: no dice «fotos» si
    alguno no tiene foto.
    """
    publicos = PorUbicar.objects.publicos()
    total = publicos.count()
    fotos = publicos.exclude(foto="").exclude(foto__isnull=True).count()
    textos = total - fotos
    partes = []
    if fotos:
        partes.append("una foto" if fotos == 1 else f"{fotos} fotos")
    if textos:
        partes.append("un aviso sin foto" if textos == 1 else f"{textos} avisos sin foto")
    frase = " y ".join(partes)
    frase = (frase[:1].upper() + frase[1:] + (" espera" if total == 1 else " esperan")) if total else ""
    return {"total": total, "total_fotos": fotos, "total_textos": textos, "frase": frase}
