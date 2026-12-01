# SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
# Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito.
# Imagen de la plataforma: Django + GeoDjango. La misma sirve para la web, el trabajador, el reloj,
# el satélite, los comentarios de /estudios y las tareas puntuales (cli); solo cambia el comando.
# En el servidor estándar la construye «deploy» con --build-arg REF=<sha> (ver DEPLOY.md).
FROM python:3.12.16-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HOME=/tmp
# HOME=/tmp: el usuario 10001 no tiene carpeta propia y hay librerías que escriben en ~ (cachés).
# gdal-bin trae GDAL, GEOS y PROJ, que GeoDjango carga en tiempo de ejecución.
RUN apt-get update \
 && apt-get install -y --no-install-recommends gdal-bin \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Las versiones exactas de producción (requisitos-fijos.txt); requisitos.txt dice solo los rangos.
COPY requisitos-fijos.txt .
RUN pip install -r requisitos-fijos.txt
COPY . .
# Reúne los archivos estáticos para que los sirva WhiteNoise. DEPURAR=1 solo para que los ajustes
# carguen sin claves: collectstatic no toca la base ni firma nada.
RUN DEPURAR=1 python manage.py collectstatic --noinput

# Usuario sin privilegios. El código queda de root: el proceso no puede modificarlo.
# Lo que la app escribe va a carpetas montadas: /datos (fotos y comentarios) y /srv/clima/datos.
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001
EXPOSE 8000
# Al final para no invalidar la caché: «deploy» pasa el commit y /salud/ lo muestra.
ARG REF=dev
ENV APP_VERSION=${REF}

# Sin migrate al arrancar: las migraciones son un paso de «deploy» (docker compose run --rm cli).
# Sin HEALTHCHECK: lo define el compose. De qué IP se aceptan cabeceras de proxy lo dice
# FORWARDED_ALLOW_IPS (la pone el compose); Django usa X-Forwarded-Proto por SECURE_PROXY_SSL_HEADER.
CMD ["gunicorn", "plataforma.wsgi", "-b", "0.0.0.0:8000", "-k", "gthread", "-w", "3", "--threads", "2", \
     "--timeout", "60", "--max-requests", "1000", "--max-requests-jitter", "100", \
     "--worker-tmp-dir", "/dev/shm", "--error-logfile", "-"]
