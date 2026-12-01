# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Repasa «Ayúdanos a ubicar» con la regla de reglas.vale_ubicar y guarda lo que no vale la pena pedir.

Nunca borra: lo que sale de la cola pasa a «guardada» y se devuelve con --devolver o desde el admin.

    manage.py ubicar_depurar                  ensayo: cuenta y muestra ejemplos, no cambia nada
    manage.py ubicar_depurar --aplicar        guarda lo pendiente o en revisión que no vale
    manage.py ubicar_depurar --guardar ID…    guarda esos elementos (id público), valgan o no
    manage.py ubicar_depurar --devolver ID…   los devuelve a la cola (al estado que tenían)
    manage.py ubicar_depurar --reconsiderar   ensayo: lo que guardó el filtro y hoy sí vale (--aplicar lo devuelve)

Los ejemplos se imprimen recortados: el texto ya llega sin nombres ni teléfonos.
"""
from django.core.management.base import BaseCommand, CommandError

from reportes import reglas
from reportes.models import EstadoUbicar, PorUbicar


def _corto(texto, n=70):
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= n else texto[: n - 1] + "…"


class Command(BaseCommand):
    help = "Saca de «Ayúdanos a ubicar» lo que no revela riesgo ni mejora el mapa (sin borrar)."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true")
        parser.add_argument("--guardar", nargs="+", metavar="ID")
        parser.add_argument("--devolver", nargs="+", metavar="ID")
        parser.add_argument("--motivo", default="retirada por coordinación: no revela riesgo ni mejora el mapa")
        parser.add_argument("--reconsiderar", action="store_true")
        parser.add_argument("--ejemplos", type=int, default=5)

    def handle(self, *args, aplicar=False, guardar=None, devolver=None, motivo="", ejemplos=5, reconsiderar=False, **kw):
        if reconsiderar:
            return self.reconsiderar(aplicar, ejemplos)
        if guardar or devolver:
            for ident in guardar or devolver:
                item = PorUbicar.objects.filter(id_publico=ident).first()
                if not item:
                    raise CommandError(f"No existe {ident}")
                hecho = reglas.guardar_sin_ubicar(item, motivo) if guardar else reglas.devolver_a_la_cola(item)
                self.stdout.write(f"{ident}: {'hecho' if hecho else 'sin cambio'} → {item.estado}")
            return

        publicos = set(PorUbicar.objects.publicos().values_list("pk", flat=True))
        quedan, salen = [], []
        for item in PorUbicar.objects.filter(estado__in=[EstadoUbicar.PENDIENTE, EstadoUbicar.REVISION], reporte__isnull=True).select_related("pista"):
            vale, porque = reglas.vale_ubicar(texto=item.texto, tiene_foto=bool(item.foto), clasificacion=item.clasificacion, pista=item.pista)
            (quedan if vale else salen).append((item, porque, item.estado))
            if not vale and aplicar:
                reglas.guardar_sin_ubicar(item, f"filtro: {porque}")

        # El mismo texto de la misma ráfaga (varias fotos): se pide ubicar uno solo.
        vivos = [i for i, _, _ in quedan]
        for repetido, original in reglas.repetidos(vivos):
            fila = next(f for f in quedan if f[0] is repetido)
            quedan.remove(fila)
            salen.append((repetido, f"repetido de {original.id_publico}", fila[2]))
            if aplicar:
                reglas.guardar_sin_ubicar(repetido, f"filtro: repetido de {original.id_publico}")

        def cuenta(lista, estado, solo_publicos=False):
            return sum(1 for i, _, antes in lista if antes == estado and (not solo_publicos or i.pk in publicos))

        self.stdout.write("Ensayo: no se cambió nada." if not aplicar else "Aplicado.")
        for nombre, lista in (("Quedan", quedan), ("Salen", salen)):
            self.stdout.write(
                f"{nombre}: {len(lista)} (en la cola pública {cuenta(lista, EstadoUbicar.PENDIENTE, True)}, "
                f"pendientes {cuenta(lista, EstadoUbicar.PENDIENTE)}, en revisión {cuenta(lista, EstadoUbicar.REVISION)}; "
                f"con foto {sum(1 for i, _, _ in lista if i.foto)})"
            )
            for item, porque, _ in lista[:ejemplos]:
                self.stdout.write(f"  {item.id_publico} {'foto' if item.foto else 'texto'} · {_corto(item.texto)}{' · ' + porque if porque else ''}")

    def reconsiderar(self, aplicar, ejemplos):
        """Lo que sacó el filtro («filtro: …») y con la regla de hoy sí vale. Nunca lo retirado a mano ni los repetidos."""
        from collections import Counter

        vuelven, siguen = [], Counter()
        for item in PorUbicar.objects.filter(estado=EstadoUbicar.DESCARTADO, clasificacion__guardada=True).select_related("pista"):
            motivo = item.motivo_revision or ""
            if not motivo.startswith("filtro:") or "repetido" in motivo:
                siguen[motivo.split(" (")[0][:60] or "sin motivo"] += 1
                continue
            vale, porque = reglas.vale_ubicar(texto=item.texto, tiene_foto=bool(item.foto), clasificacion=item.clasificacion, pista=item.pista)
            if vale:
                vuelven.append(item)
                if aplicar:
                    reglas.devolver_a_la_cola(item)
            else:
                siguen[porque] += 1
        self.stdout.write(("Aplicado." if aplicar else "Ensayo: no se cambió nada.") + f" Vuelven: {len(vuelven)} (con foto {sum(1 for i in vuelven if i.foto)})")
        for item in vuelven[:ejemplos]:
            self.stdout.write(f"  {item.id_publico} {'foto' if item.foto else 'texto'} · {_corto(item.texto)} · antes: {item.motivo_revision}")
        self.stdout.write("Siguen fuera:")
        for motivo, n in siguen.most_common():
            self.stdout.write(f"  {n} · {motivo}")
