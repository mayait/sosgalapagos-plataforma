# Despliegue en el servidor

> **Servidor anterior.** Esto describe el servidor 152.44.45.89. La plataforma se muda al servidor estándar: allí se despliega con [`DEPLOY.md`](../DEPLOY.md) (`ssh vps deploy sosgalapagos`), sin `desplegar.sh` ni `migrate` al arrancar. Hasta el corte, lo de aquí sigue valiendo.

El mapa de riesgos corre en el mismo servidor que el sitio (152.44.45.89), detrás del mismo Caddy, en `https://sosgalapagos.org/riesgos/`.

**Solo añade.** Es un proyecto de Compose aparte del sitio y no reinicia nada de lo que ya corre. `/mapas`, `/clima` y la portada no se tocan.

```
Cloudflare ─► Caddy del sitio ─┬─ /mapas/  /clima/  /          lo de siempre
                               └─ /riesgos/*  ─► plataforma:8000   (este repo)
                                                 │
                              postgis · trabajador · reloj      proyecto «sosgalapagos-plataforma»
```

La plataforma lee, en solo lectura, dos cosas que ya publican otros: la lluvia de `/clima` (`/srv/sosgalapagos-clima`) y las capas de `/mapas` (por la web).

Todo lo de la plataforma vive bajo `/riesgos/`: páginas, `/riesgos/api/`, `/riesgos/admin/`, estáticos y fotos. El sitio actual ya usa `/api` y `/admin`, así que no se comparten.

## 1. La primera vez

```bash
ssh root@152.44.45.89
git clone https://github.com/mayait/sosgalapagos-plataforma.git /opt/sosgalapagos-plataforma
/opt/sosgalapagos-plataforma/despliegue/produccion/desplegar.sh   # crea el .env con claves nuevas, construye y levanta
```

## 2. La ruta en Caddy

Está en `mayait/sosgalapagos`, `deploy/sosgalapagos/Caddyfile`, antes del `handle` final:

```
	redir /riesgos /riesgos/ permanent
	handle /riesgos/* {
		reverse_proxy plataforma:8000
	}
```

Para aplicarla **sin reiniciar Caddy** (un reinicio corta todo el sitio unos segundos):

```bash
cd /opt/sosgalapagos && git pull --ff-only
cd deploy/sosgalapagos
docker compose cp Caddyfile caddy:/tmp/Caddyfile
docker compose exec -T caddy caddy validate --config /tmp/Caddyfile --adapter caddyfile   # si falla, no seguir
docker compose exec -T caddy caddy reload   --config /tmp/Caddyfile --adapter caddyfile
```

El archivo del repo queda igual que el que está cargado, así que el próximo reinicio de Caddy no cambia nada.

## 3. Actualizar

```bash
/opt/sosgalapagos-plataforma/despliegue/produccion/desplegar.sh
```

## 4. Comprobar

```bash
curl -sI https://sosgalapagos.org/riesgos/ | head -1
curl -s  https://sosgalapagos.org/riesgos/api/reportes/vivos.geojson | head -c 200
curl -sI https://sosgalapagos.org/mapas/capas.json | head -1   # los datos siguen igual
curl -sI https://sosgalapagos.org/mapas/ | head -1      # 302 a /riesgos/
curl -sI https://sosgalapagos.org/clima/ | head -1      # sigue igual
cd /opt/sosgalapagos-plataforma/despliegue/produccion && docker compose ps
```

## 5. Volver atrás

- **Quitar la ruta:** revertir el commit del `Caddyfile` y repetir el paso 2. `/riesgos/` deja de responder y lo demás sigue igual.
- **Parar la plataforma:** `docker compose stop` en `despliegue/produccion`. Los datos quedan en los volúmenes `bd` y `medios`. No se borra nada.

## 6. Cuenta de coordinación

```bash
cd /opt/sosgalapagos-plataforma/despliegue/produccion
docker compose exec plataforma python manage.py createsuperuser
```

Se entra en `https://sosgalapagos.org/riesgos/admin/`. Ahí se revisan y publican las fotos y notas de los vecinos.

## Relieve del 3D

Las teselas de cota se generan en `sosgalapagos-datos` (`geodatos/scripts/37_teselas_relieve3d.py`) y se suben a una carpeta propia de la plataforma, sin tocar `/mapas`:

```bash
rsync -az geodatos/teselas/relieve3d/ root@152.44.45.89:/srv/sosgalapagos-relieve3d/
```

La plataforma las sirve en `/riesgos/relieve3d/`. No hace falta reiniciar nada.

## Pendiente

- [ ] Sumar la base (`bd`) y las fotos (`medios`) al respaldo diario del servidor.
- [ ] Marcar `version.txt` de `/mapas` como «no guardar» en Caddy, para que el mapa se entere antes de una publicación nueva.

## Respaldo

`despliegue/produccion/respaldo.sh` guarda cada día un volcado de la base (reportes, clima, avisos) y las fotos en `/var/lib/sosgalapagos-plataforma/respaldos`, y conserva 14. Lo corre `sosgalapagos-plataforma-respaldo.timer`:

```bash
cp despliegue/produccion/sosgalapagos-plataforma-respaldo.* /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now sosgalapagos-plataforma-respaldo.timer
```

Para restaurar: `gunzip -c plataforma-AAAA-MM-DD.sql.gz | docker compose exec -T postgis psql -U plataforma -d plataforma` sobre una base vacía.

