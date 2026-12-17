# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""La portada solo enlaza a donar por la USFQ (decisión de Julián, 17-dic-2026).

Norton marcó sosgalapagos.org como phishing: un dominio nuevo que, en plena emergencia, pide
donaciones con un PayPal y cuentas bancarias de terceros. Las demás organizaciones quedan solo con
sus canales (Instagram, Facebook, su sitio): se borran sus enlaces para donar y sus datos de
transferencia.
"""
from django.db import migrations


def limpiar(apps, schema_editor):
    Organizacion = apps.get_model("portada", "Organizacion")
    Organizacion.objects.exclude(donar__contains="usfq.edu.ec").exclude(donar="").update(donar="", donar_texto="Donar")
    Organizacion.objects.exclude(pago="").update(pago="")


class Migration(migrations.Migration):
    dependencies = [("portada", "0003_situacion_caduca_patitas")]
    operations = [migrations.RunPython(limpiar, migrations.RunPython.noop)]
