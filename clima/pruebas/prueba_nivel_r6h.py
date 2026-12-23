# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Pruebas de la ventana de lluvia de 6 horas (R6h) en la regla del nivel. Sin base: se llama a la evaluación con series armadas aquí.

Los milímetros salen de la regla, no se escriben a mano: cambiar un umbral en el JSON no debe romper estas pruebas.
La lluvia es sintética; el contraste con toda la lluvia medida se hizo aparte (docs/lecciones.md)."""
import copy
from datetime import datetime, timedelta, timezone

import pytest

from clima import alertas, nivel
from portada import ahora as portada_ahora

FIN = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)
ORDEN = [n["nivel"] for n in nivel.REGLA["niveles"]]  # de mayor a menor
CLAVES = {k for k, _ in nivel.VENTANAS}
PLUVIOMETRO = {"la-cascada": "inamhi/M0191", "santa-cruz-alta": "ambient/miconia", "san-cristobal": "inamhi/M0221"}


@pytest.fixture(autouse=True)
def sin_danos(monkeypatch):
    monkeypatch.setattr(nivel, "_DANOS", {})


def _zona(zid, regla=None):
    return next(z for z in (regla or nivel.REGLA)["zonas"] if z["id"] == zid)


def _umbral(zid, nv, ventana="R6h"):
    return nivel._umbrales(_zona(zid), next(n for n in nivel.REGLA["niveles"] if n["nivel"] == nv))[ventana]


def _serie(mm_por_hora, horas_antes=0, corte=None):
    """{instante: mm en 5 min} de los últimos 7 días. mm_por_hora: lista, de la hora más antigua a la última.
    horas_antes: cuántas horas secas hay entre esa lluvia y FIN. corte: (desde, hasta) en horas antes de FIN, sin datos."""
    filas = []
    for i in range(7 * 24 * 12):
        t = FIN - timedelta(minutes=5 * i)
        h = i // 12  # horas completas antes de FIN
        if corte and corte[0] <= h < corte[1]:
            continue
        k = h - horas_antes
        filas.append((t.timestamp(), mm_por_hora[-1 - k] / 12 if 0 <= k < len(mm_por_hora) else 0.0))
    filas.sort()
    ts, cs, cn = [], [0.0], [0]
    for t, v in filas:
        ts.append(t)
        cs.append(cs[-1] + v)
        cn.append(cn[-1] + 1)
    return ts, cs, cn


def _evaluar(zid, serie, fin=FIN, regla=None):
    clave = PLUVIOMETRO[zid]
    with pytest.MonkeyPatch.context() as m:  # los umbrales generales se leen de REGLA, no de la zona
        m.setattr(nivel, "REGLA", regla or nivel.REGLA)
        nv, R, ant, detalle, _ = nivel._evaluar({clave: (clave.split("/")[0], serie)}, _zona(zid, regla), fin, {})
    return (nv["nivel"] if nv else None), R, (ant[2] if ant else None), detalle


@pytest.fixture
def regla_sin_6h():
    """La regla anterior: la misma, sin los umbrales de 6 h."""
    r = copy.deepcopy(nivel.REGLA)
    for u in [n.get("si_alguno", {}) for n in r["niveles"]] + [u for z in r["zonas"] for u in (z.get("umbrales") or {}).values()]:
        u.pop("R6h", None)
    return r


# ── El JSON y el código hablan de las mismas ventanas ────────────────────────
def prueba_todo_umbral_del_json_nombra_una_ventana_que_el_codigo_calcula():
    """Un umbral con una ventana desconocida se ignoraría en silencio."""
    usadas = {k for n in nivel.REGLA["niveles"] for k in n.get("si_alguno", {})}
    usadas |= {k for z in nivel.REGLA["zonas"] for u in (z.get("umbrales") or {}).values() for k in u}
    usadas |= set(nivel.REGLA["cobertura_ventanas"])
    assert usadas <= CLAVES, f"ventanas sin calcular: {usadas - CLAVES}"
    assert CLAVES == set(portada_ahora.VENTANA_TXT)  # la portada sabe nombrarlas todas


def prueba_los_niveles_de_cada_zona_existen_y_todos_traen_6_h_en_orden():
    for z in nivel.REGLA["zonas"]:
        assert set(z.get("umbrales") or {}) <= set(ORDEN)
        por_nivel = [_umbral(z["id"], nv) for nv in ORDEN[:-1]]
        assert por_nivel == sorted(por_nivel, reverse=True) and len(set(por_nivel)) == 3
        for nv in ORDEN[:-1]:  # fuera de este rango, la ventana de 6 h no podría disparar nunca
            r3, r24 = _umbral(z["id"], nv, "R3h"), _umbral(z["id"], nv, "R24h")
            assert r3 < _umbral(z["id"], nv) < min(2 * r3, r24)


# ── La ventana ───────────────────────────────────────────────────────────────
def prueba_r6h_suma_seis_horas_y_ni_una_mas():
    _, R, _, _ = _evaluar("la-cascada", _serie([7, 1, 2, 3, 4, 5, 6]))
    assert R["R6h"] == 21.0 and R["R3h"] == 15.0 and R["R24h"] == 28.0


@pytest.mark.parametrize("zid", list(PLUVIOMETRO))
@pytest.mark.parametrize("nv", ORDEN[:-1])
def prueba_el_umbral_de_6_h_de_cada_zona_sube_el_nivel(zid, nv, regla_sin_6h):
    u = _umbral(zid, nv)
    parejo = _serie([(u + 0.6) / 6] * 6)  # lluvia pareja: supera el umbral de 6 h y no el de 1, 3 ni 24 h
    assert _evaluar(zid, parejo)[0] == nv
    assert _evaluar(zid, parejo, regla=regla_sin_6h)[0] == ORDEN[ORDEN.index(nv) + 1]  # sin R6h quedaba un nivel más abajo
    assert _evaluar(zid, _serie([(u - 0.6) / 6] * 6))[0] == ORDEN[ORDEN.index(nv) + 1]  # y un poco menos no alcanza


def prueba_el_suelo_humedo_rebaja_tambien_el_umbral_de_6_h():
    minimo = nivel.REGLA["humedad_antecedente"]["humedo"]["min"]
    for zid, rebaja in (("la-cascada", True), ("santa-cruz-alta", True), ("san-cristobal", False)):
        mm = _umbral(zid, "medio") * 0.8 + 0.6  # entre el umbral rebajado y el normal
        lluvia = [mm / 6] * 6
        assert _evaluar(zid, _serie(lluvia))[0] == "bajo"
        # Lo mismo, después de días húmedos (dos días antes, fuera de las ventanas de 24 h).
        humedo = _serie([(minimo + 5) / 12] * 12 + [0] * 36 + lluvia)
        n, R, factor, _ = _evaluar(zid, humedo)
        assert R["R6h"] == round(mm, 1) and (n, factor) == (("medio", 0.8) if rebaja else ("bajo", 1.0))


def prueba_un_corte_no_deja_fuera_a_la_estacion_y_r6h_se_queda_corta():
    # Sin datos de hace 4 a hace 6 horas: la cobertura solo se exige en 1 y 3 h.
    n, R, _, detalle = _evaluar("la-cascada", _serie([10] * 6, corte=(4, 6)))
    assert detalle and [d["usada"] for d in detalle if "mm" in d] == [True]
    assert R["R6h"] == 40.0 and R["R3h"] == 30.0 and n == "medio"
    # Un corte en la última hora y media sí la deja fuera, aunque en 6 h tenga casi todo.
    serie = _serie([10] * 6, corte=(1, 3))
    assert _evaluar("la-cascada", serie)[0] is None


# ── No regresión ─────────────────────────────────────────────────────────────
def prueba_la_regla_nueva_solo_cambia_el_nivel_donde_dispara_r6h(regla_sin_6h):
    """Una tormenta cada 5 min durante 48 h: el nivel nuevo es el de antes, salvo donde R6h supera su umbral, y ahí solo sube."""
    tormenta = [0, 2, 5, 9, 14, 22, 18, 12, 9, 6, 3, 1, 0, 0, 4, 9, 9, 9, 9, 9, 2, 0, 0, 0]
    cambios = 0
    for zid in PLUVIOMETRO:
        for escala in (0.6, 1.0, 1.6, 2.4):
            serie = _serie([x * escala for x in tormenta], horas_antes=12)
            for i in range(48 * 12):
                fin = FIN - timedelta(minutes=5 * i)
                nuevo, R, factor, _ = _evaluar(zid, serie, fin)
                viejo, R_viejo, _, _ = _evaluar(zid, serie, fin, regla_sin_6h)
                assert R == R_viejo
                if nuevo != viejo:
                    cambios += 1
                    assert ORDEN.index(nuevo) < ORDEN.index(viejo) and R["R6h"] >= _umbral(zid, nuevo) * factor
    assert cambios  # si no cambia ninguno, la prueba no estaría mirando nada


# ── Cómo se dice ─────────────────────────────────────────────────────────────
def prueba_el_aviso_nombra_las_6_h_solo_si_suman_algo():
    assert alertas._medido({"R1h": 31.6, "R3h": 48.2, "R6h": 60.4}) == "32 mm en la última hora, 48 en tres horas y 60 en seis horas"
    assert alertas._medido({"R1h": 31.6, "R3h": 48.2, "R6h": 48.4}) == "32 mm en la última hora y 48 en tres horas"
    assert alertas._medido({"R1h": 31.6, "R3h": 32.0, "R6h": 45.0}) == "32 mm en la última hora y 45 en seis horas"
    assert alertas._medido({"R1h": 31.6}) == "32 mm en la última hora"  # un nivel guardado antes de la regla 0.3


def prueba_la_causa_dice_6_h_cuando_es_esa_ventana():
    u = _umbral("la-cascada", "alto")
    zona = {"nivel": "alto", "factor": 1.0, "_regla": _zona("la-cascada"), "R": {"R1h": 0.2, "R3h": 20.0, "R6h": u + 3, "R24h": u + 4, "R72h": u + 4}}
    assert portada_ahora.causa(zona) == f"Sigue alto por lo que llovió en las últimas 6 h ({u + 3} mm)."
