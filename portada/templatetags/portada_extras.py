# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""Etiquetas de plantilla de las páginas del sitio (base.html y portada).

`captura` guarda lo que se pinta entre sus etiquetas en una variable, para usarlo más de una vez.
base.html la usa para que el título y la descripción de cada página salgan también en la vista
previa que arma WhatsApp (og:title y og:description): Django no deja repetir un {% block %}.
"""
from django import template
from django.utils.safestring import mark_safe

register = template.Library()


class CapturaNode(template.Node):
    def __init__(self, nombre, nodelist):
        self.nombre = nombre
        self.nodelist = nodelist

    def render(self, context):
        # Se queda en el nivel del contexto donde está la etiqueta: en base.html, fuera de todo bloque,
        # dura hasta el final de la página.
        context[self.nombre] = mark_safe(" ".join(self.nodelist.render(context).split()))
        return ""


@register.tag
def captura(parser, token):
    """{% captura nombre %}…{% endcaptura %}: lo de adentro, sin espacios de más, queda en «nombre»."""
    partes = token.split_contents()
    if len(partes) != 2:
        raise template.TemplateSyntaxError("Uso: {% captura nombre %}…{% endcaptura %}")
    nodelist = parser.parse(("endcaptura",))
    parser.delete_first_token()
    return CapturaNode(partes[1], nodelist)
