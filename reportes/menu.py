# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
"""El menú del sitio: los destinos y el aviso general, en un solo lugar.

De aquí salen los enlaces de respaldo que pinta el servidor (parciales/menu.html) y la lista que
usa el componente /riesgos/app.js para pintar la barra y el panel en cualquier página del sitio.
El panel de /clima/ (repositorio de datos) lleva una copia de los enlaces de respaldo: si cambia
un destino aquí, cámbielo también allí.
"""

# Dónde va cada destino: en la barra del escritorio, solo en «Más» o fuera del menú.
BARRA, MAS, FUERA_DEL_MENU = True, False, None

# (nombre, ruta, dónde va). Menú por tareas, en palabras de vecino (1-dic-2026).
# Coordinación entra por /riesgos/admin/, sin enlace en el menú.
DESTINOS = [
    ("Inicio", "/", BARRA),
    ("Mapa de riesgos", "/riesgos/", BARRA),
    ("Clima", "/clima/", BARRA),
    ("Línea del tiempo", "/riesgos/informe/", BARRA),
    ("Reportar", "/riesgos/reportar/", MAS),
    ("Necesito ayuda", "/#ayuda", MAS),
    ("Quiero ayudar", "/#quieres-ayudar", MAS),
    ("Ayúdanos a ubicar", "/riesgos/ubicar/", MAS),
    ("Vecinos que más avisan", "/riesgos/puntos/", MAS),
    ("Descargar capas", "/riesgos/descargas/", MAS),
    ("Privacidad", "/privacidad", MAS),  # una sola política para todo el sitio
    # «Lluvia y viento» ya es parte de /clima/ y su ruta redirige allí. Sigue en la lista solo
    # porque la portada (portada/contenido.py) toma de aquí el nombre de su píldora: se quita
    # cuando la rama ux-portada deje de leerlo.
    ("Lluvia y viento", "/riesgos/mapa-del-tiempo/", FUERA_DEL_MENU),
]

# Aviso general, igual en todas las páginas. El corto cabe en la línea del teléfono; el largo va
# en el escritorio y al pie del panel del menú.
AVISO_TITULO = "Información de apoyo de SOS Galápagos (USFQ), no oficial."
AVISO_RESTO = "Las alertas las da el COE y el pronóstico oficial es del INAMHI."


def destinos():
    return [{"nombre": n, "ruta": r, "barra": b} for n, r, b in DESTINOS if b is not FUERA_DEL_MENU]
