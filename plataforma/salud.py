# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""GET /salud/ → 200 si el proceso responde y llega a la base; 503 si no.

Lo usan el healthcheck del contenedor, `docker compose up --wait`, el despliegue (que compara
"version" con el commit que acaba de levantar) y el monitor externo (Gatus). Sin login, sin caché
y sin tocar sesiones. No dice nada del clima ni de los reportes: solo que la web y la base están.
"""
import logging
import os

from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

log = logging.getLogger(__name__)


@login_not_required
@never_cache
@require_safe
def salud(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception as error:
        # Una línea, sin traza: el healthcheck pregunta cada 15 s mientras dure la caída.
        resumen = str(error).splitlines()[0] if str(error) else type(error).__name__
        log.warning("salud: la base no responde: %s", resumen)
        return JsonResponse({"ok": False}, status=503)
    # El despliegue busca literalmente "version": "<sha>": no se cambia el nombre de la clave.
    return JsonResponse({"ok": True, "version": os.environ.get("APP_VERSION", "")})
