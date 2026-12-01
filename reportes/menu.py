# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""El menú del sitio: los destinos y el aviso general, en un solo lugar.

De aquí salen los enlaces de respaldo que pinta el servidor (parciales/menu.html) y la lista que
usa el componente /riesgos/app.js para pintar la barra y el panel en cualquier página del sitio.
El panel de /clima/ (repositorio de datos) lleva una copia de los enlaces de respaldo: si cambia
un destino aquí, cámbielo también allí.
"""

# (nombre, ruta, dónde va): True en la barra del escritorio, False solo en «Más», None fuera del menú.
# Menú por tareas, en palabras de vecino (1-dic-2026). Coordinación entra por /riesgos/admin/,
# sin enlace en el menú.
DESTINOS = [
    ("Inicio", "/", True),
    ("Mapa de riesgos", "/riesgos/", True),
    ("Clima", "/clima/", True),
    ("Línea del tiempo", "/riesgos/informe/", True),
    ("Reportar", "/riesgos/reportar/", False),
    ("Necesito ayuda", "/#ayuda", False),
    ("Quiero ayudar", "/#quieres-ayudar", False),
    ("Ayúdanos a ubicar", "/riesgos/ubicar/", False),
    ("Vecinos que más avisan", "/riesgos/puntos/", False),
    ("Descargar capas", "/riesgos/descargas/", False),
    ("Privacidad", "/privacidad", False),  # una sola política para todo el sitio
    # Ya no va en el menú: es parte de /clima/ y la ruta redirige allí. Se queda solo porque la
    # portada (portada/contenido.py) toma de aquí el nombre de su píldora.
    ("Lluvia y viento", "/riesgos/mapa-del-tiempo/", None),
]

# Aviso general, igual en todas las páginas. El corto cabe en la línea del teléfono; el largo va
# en el escritorio y al pie del panel del menú.
AVISO_TITULO = "Información de apoyo de SOS Galápagos (USFQ), no oficial."
AVISO_RESTO = "Las alertas las da el COE y el pronóstico oficial es del INAMHI."


def destinos():
    return [{"nombre": n, "ruta": r, "barra": b} for n, r, b in DESTINOS if b is not None]
