# Despliegue de sosgalapagos

> Cómo corre la plataforma en el **servidor estándar** (un Caddy, un Postgres compartido, todo en Docker
> Compose). Lo común a todas las apps (Caddy, Postgres, respaldos, firewall) está en el repo `infra`, no aquí.
> Mientras no se haga el corte al servidor nuevo, el servidor anterior (152.44.45.89) sigue con
> [`despliegue/servidor.md`](despliegue/servidor.md) y `despliegue/produccion/desplegar.sh`.

| | |
|---|---|
| App (proyecto Compose, imagen, base y rol) | `sosgalapagos` |
| Dominio | `https://sosgalapagos.org` (zona `sosgalapagos.org` en Cloudflare, proxied). `www` redirige al dominio raíz |
| Servidor | `ssh vps` (solo por Tailscale) |
| Repo | `github.com/mayait/sosgalapagos-plataforma`, rama `main` |
| Python / servidor de aplicaciones | 3.12 · gunicorn gthread (3 procesos × 2 hilos). Imagen: `despliegue/Dockerfile` |
| Salud | `GET /salud/` → 200 y `{"ok": true, "version": "<sha>"}`; 503 si la base no responde |
| Datos personales | Sí, pocos: fotos de reportes (sin metadatos), apodos, teléfonos resumidos con clave, suscripciones de avisos, comentarios de /estudios (nombre opcional). De vecinos de Galápagos |
| Ventana de deploy | **Sin alerta activa** y con aviso a las otras sesiones (`docs/lecciones.md`, 22-nov) |

## Qué corre

| Servicio | Comando | Para qué |
|---|---|---|
| `web` | CMD de la imagen (gunicorn) | Portada, `/riesgos/`, API, administración, `/salud/` |
| `worker` | `manage.py db_worker` | Cola de tareas en la base: clima, avisos, cierres, WhatsApp |
| `reloj` | `manage.py reloj` | Encola cada minuto las tareas periódicas. **No hay timers systemd**: todo lo periódico pasa por aquí |
| `satelite` | `manage.py clima_satelite --bucle` | GOES-19 cada 5 minutos (768 MB, 1 CPU, `nice`) |
| `comentarios` | `despliegue/sitio/comentarios/servidor.py` | API de comentarios de `/estudios/` (SQLite). Misma imagen, sin base ni secretos |
| `cli` | `manage.py <orden>` | Migraciones (las corre `deploy`) y tareas puntuales. No arranca con `up` |

## Dónde vive cada cosa

| Qué | Dónde |
|---|---|
| Imagen | `despliegue/Dockerfile` → `sosgalapagos:<sha>`, construida en el servidor. Versiones exactas en `requisitos-fijos.txt` |
| Compose | Plantilla: `deploy/compose.yml`. **Manda** `apps/sosgalapagos/compose.yml` del repo `infra` |
| Datos de la app para los scripts | `apps/sosgalapagos/deploy.conf` en `infra` (plantilla: `deploy/deploy.conf`) |
| Sitio de Caddy | `edge/sites/sosgalapagos.caddy` en `infra` (plantilla: `deploy/sosgalapagos.caddy`, que viene de `despliegue/sitio/Caddyfile`) |
| Secretos | 1Password, nota segura `sosgalapagos prod` (el `.env` completo) → `/srv/secretos/sosgalapagos.env` (root, 600) |
| Base | Postgres compartido, base y rol `sosgalapagos`, extensión PostGIS (`DATABASE_URL=postgis://sosgalapagos:…@postgres/sosgalapagos`) |
| Fotos y documentos | `/srv/datos/sosgalapagos/medios` → `/datos/medios` |
| Comentarios de /estudios | `/srv/datos/sosgalapagos/comentarios/comentarios.sqlite` |
| Datos del clima que publica `/clima/` | `/srv/sosgalapagos-clima/datos` (la plataforma escribe; Caddy sirve) |
| Carpetas que publican otros repos | `/srv/sosgalapagos-{mapas,estudios,descargas,relieve3d}` y `/srv/sosgalapagos-privado` (ver abajo) |
| Respaldos | `/srv/respaldos/sosgalapagos/` (7 días) + copia diaria en el home server (30 diarios, 12 mensuales) |

Las carpetas donde escribe la plataforma (`/srv/datos/sosgalapagos/*` y `/srv/sosgalapagos-clima/datos`) son
del usuario 10001, el de la imagen. Todo cambio en el servidor es un commit en `infra` y `ssh vps infra-actualizar`.

### Quién publica en `/srv/sosgalapagos-*`

| Carpeta | La publica | Con |
|---|---|---|
| `/srv/sosgalapagos-mapas` | `sosgalapagos-datos` | `servidores/publicar.sh mapas` |
| `/srv/sosgalapagos-clima` (solo `index.html`) | `sosgalapagos-datos` | `servidores/publicar.sh clima` |
| `/srv/sosgalapagos-clima/datos` | esta plataforma | el `worker` |
| `/srv/sosgalapagos-descargas` | `sosgalapagos-datos` | `servidores/publicar.sh descargas` |
| `/srv/sosgalapagos-estudios` | `sosgalapagos-informes` | `publicar.sh` |
| `/srv/sosgalapagos-relieve3d` | `sosgalapagos-datos` | a mano: `rsync -az --exclude '._*' geodatos/teselas/relieve3d/ vps:/srv/sosgalapagos-relieve3d/` |
| `/srv/sosgalapagos-privado` | `estudiantes-riesgo-nino` y a mano | `servidor/publicar.sh` |

Todos usan el alias `vps` de `~/.ssh/config` (variable `SERVIDOR`).

## Desarrollo local

Sin cambios: `despliegue/local.sh` con `container` (Apple) y la base PostGIS local (ver `README.md`).
Pruebas: `despliegue/local.sh pruebas`. La CI las corre dentro de la imagen de producción.

## Alta (una sola vez)

1. **1Password**: nota `sosgalapagos prod` con el `.env` del servidor anterior **más** `DATABASE_URL`
   (`postgis://sosgalapagos:<clave de 32 letras y dígitos>@postgres/sosgalapagos`).
2. **Repo `infra`**: `deploy/compose.yml` → `apps/sosgalapagos/compose.yml`, `deploy/deploy.conf` →
   `apps/sosgalapagos/deploy.conf`, `deploy/sosgalapagos.caddy` → `edge/sites/sosgalapagos.caddy`, y los
   montajes de las carpetas en `edge/compose.yml` (lista en la cabecera de `deploy/sosgalapagos.caddy`).
3. **Secretos al servidor**:
   ```bash
   $ op read "op://Private/sosgalapagos prod/notesPlain" | ssh vps 'sudo install -m 600 /dev/stdin /srv/secretos/sosgalapagos.env'
   ```
4. `ssh vps nueva-app sosgalapagos mayait/sosgalapagos-plataforma` (rol, base con PostGIS, carpetas, llave).
5. Carpetas: `/srv/datos/sosgalapagos/comentarios` y `/srv/sosgalapagos-clima/datos` del usuario 10001.
6. Restaurar la base y copiar los archivos del servidor anterior (con la app vieja parada), primer `deploy`,
   DNS, Gatus y la primera prueba de restauración.

## Desplegar

```bash
$ gh run list --commit <sha>                  # la CI de ese commit de main debe estar en verde
$ ssh vps deploy sosgalapagos [sha]           # sin sha: la punta de origin/main
```

`deploy` comprueba que el commit está en `origin/main`, construye la imagen, respalda la base, aplica
migraciones, levanta y comprueba que `/salud/` responde con el sha nuevo. Si la versión nueva no queda
sana, vuelve sola a la anterior. Antes: que no haya alerta activa y que ninguna otra sesión esté desplegando.

```bash
$ curl -s https://sosgalapagos.org/salud/      # "version" = el sha desplegado
```

Después de un deploy que cambie la lectura de zonas, se recargan a mano (antes lo hacía `desplegar.sh`):
`docker compose run --rm cli python manage.py cargar_zonas`.

## Volver atrás

```bash
$ ssh vps 'tail -5 /srv/infra/despliegues.log'          # buscar el sha anterior
$ ssh vps deploy sosgalapagos <sha-anterior>            # la imagen anterior siempre se conserva
```

Solo deshace código; las migraciones no se deshacen (por eso son expand/contract). Si se dañaron
datos, queda restaurar el dump `pre-deploy` (lo hace el humano; ver el `DEPLOY.md` del kit en `infra`).

## Variables y secretos

Los nombres, con su explicación, en [`despliegue/produccion/env.ejemplo`](despliegue/produccion/env.ejemplo).
Los valores, en la nota `sosgalapagos prod` de 1Password y en `/srv/secretos/sosgalapagos.env`. Las
variables que no son secretas (`CLIMA_RECOGER`, `CLIMA_SALIDA`, `MEDIOS_DIR`, `RELIEVE_DIR`, `INFORMES_DIR`)
las pone el compose.

1. **Nunca** en git, iCloud, chats ni logs. Este repositorio es **público**.
2. **Los agentes de IA no leen `.env` ni `/srv/secretos`.**
3. Si un secreto se filtró, se cambia en el proveedor, en la nota y en el servidor, y se revoca el viejo.

| Variable propia | Para qué |
|---|---|
| `DATABASE_URL` | La base en el servidor estándar. Sin ella se usan `BD_*` (la Mac y el servidor anterior) |
| `CLAVE_SECRETA`, `ANFITRIONES`, `ORIGENES_CONFIABLES` | Django: firma, nombres aceptados y orígenes del CSRF. Sin `CLAVE_SECRETA` no arranca |
| `REGISTRO_NIVEL` | Opcional. Nivel del registro a la salida del contenedor (por defecto `WARNING`) |
| `WHATSAPP_MODO` | `apagado`, `ensayo` o `activo`. Hoy `ensayo`: no se cambia en la mudanza |
| El resto (`PUSH_*`, `IA_*`, `OPENWA_*`, `WHATSAPP_*`, `INGESTA_LLAVE`, `CLIMA_*`, `WINDY_MAPA_LLAVE`) | Ver `env.ejemplo` |

## Tareas periódicas

No hay timers systemd propios: el servicio `reloj` encola todo (clima cada 5 min, pronóstico cada hora,
recalibración diaria, alertas cada 5 min, descargas cada hora, el ZIP nocturno y el cierre de reportes
vencidos). El respaldo diario lo hace la plataforma del servidor (`respaldo-todas`), no esta app.

## Operación diaria

```bash
$ ssh vps estado sosgalapagos                 # contenedores, versión, últimos deploys y respaldo
$ ssh vps estado sosgalapagos logs 200        # últimas líneas de web (pueden traer datos de vecinos)
```

Moderar comentarios de `/estudios` (en el servidor, lo hace el humano):
`docker compose exec comentarios python /app/despliegue/sitio/comentarios/servidor.py listar|ocultar <id>|mostrar <id>`.

Nada de shell de Django ni `psql` sobre producción. Nunca `docker compose config` sin `--quiet`,
`docker inspect` ni `exec … env`: imprimen los secretos.

## Ensayo (en vez de staging)

Restaurar el dump de anoche en `sosgalapagos_ensayo`, levantar **solo `web`** (sin `worker`, `reloj` ni
`satelite`: mandarían avisos y mensajes duplicados), probar con
`curl --resolve sosgalapagos.org:443:<IP Tailscale> -k https://sosgalapagos.org/salud/` y borrar al terminar.
