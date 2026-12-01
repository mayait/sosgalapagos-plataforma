# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Pruebas de /salud/: responde sin login, dice la versión y avisa con 503 si la base no responde."""
from unittest import mock

import pytest

pytestmark = pytest.mark.django_db


def prueba_salud_responde_con_la_version(client, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "abc123def456")
    respuesta = client.get("/salud/")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ok": True, "version": "abc123def456"}
    assert "no-cache" in respuesta["Cache-Control"]


def prueba_salud_acepta_localhost(client):
    # El healthcheck del contenedor pregunta así, desde dentro.
    assert client.get("/salud/", HTTP_HOST="localhost:8000").status_code == 200


def prueba_salud_da_503_si_la_base_no_responde(client):
    with mock.patch("plataforma.salud.connection.cursor", side_effect=Exception("sin base")):
        respuesta = client.get("/salud/")
    assert respuesta.status_code == 503
    assert respuesta.json() == {"ok": False}


def prueba_salud_no_acepta_post(client):
    assert client.post("/salud/").status_code == 405
