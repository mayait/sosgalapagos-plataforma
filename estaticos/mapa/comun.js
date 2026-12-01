/* SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
   Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito. */
/* Utilidades compartidas: configuración, CSRF y cola de reportes sin señal. */
(function () {
  'use strict';
  const nodo = document.getElementById('configuracion');
  const SOS = (window.SOS = { cfg: nodo ? JSON.parse(nodo.textContent) : {} });

  SOS.galleta = (nombre) => {
    const m = document.cookie.match(new RegExp('(?:^|; )' + nombre + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  };
  SOS.esMovil = () => window.matchMedia('(max-width: 1023px)').matches;
  SOS.escapar = (v) =>
    String(v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

  // HTMX manda el token CSRF en cada petición. Se lee de la cookie en el momento,
  // para que sirva también en páginas guardadas por el service worker.
  document.addEventListener('htmx:configRequest', (e) => {
    e.detail.headers['X-CSRFToken'] = SOS.galleta('csrftoken');
  });

  // Versión de lo que publica /mapas (version.txt: «<commit> <fecha>»). Se pega a las
  // direcciones de capas y descargas para no mostrar archivos viejos. { v, fecha } o { v: '' }.
  SOS.versionDeMapas = async () => {
    try {
      const t = await fetch(SOS.cfg.capasUrl + 'version.txt', { cache: 'no-cache' }).then((r) => (r.ok ? r.text() : ''));
      const [commit, fecha] = t.trim().split(/\s+/);
      if (commit && fecha && !Number.isNaN(Date.parse(fecha))) return { v: `?v=${encodeURIComponent(commit)}-${Date.parse(fecha) / 1000}`, fecha };
    } catch (e) { /* sin versión */ }
    return { v: '', fecha: '' };
  };

  // ── Créditos de las capas (contrato de créditos v1, sosgalapagos-datos) ───
  // /mapas/capas.json trae por capa «creditos» (resueltos), «atribucion» (una línea corta) y
  // «licencia». Mientras no los traiga, se usa «fuente», que siempre ha estado.
  SOS.paginaCreditos = () => SOS.cfg.creditos || '/riesgos/creditos/';
  SOS.atribucionDe = (capa) => String((capa && (capa.atribucion || capa.fuente)) || '').trim();
  // La capa es un modelo de SOS si su autoría principal (el primer crédito) es SOS Galápagos o
  // tiene el rol «modelo». Sin créditos, se reconoce por cómo se describe su fuente.
  SOS.esModeloSOS = (capa) => {
    if (!capa) return false;
    const primero = Array.isArray(capa.creditos) ? capa.creditos[0] : null;
    if (primero) return primero.id === 'sos_usfq' || primero.rol === 'modelo';
    return /\bmodelo\b|estudios? SOS|estimaci[oó]n de SOS|elaboraci[oó]n propia/i.test(capa.fuente || '');
  };
  // Lo que acompaña a una capa cuando sale de la página (WhatsApp, menú de compartir). Las
  // reglas del proyecto piden que ahí sí se diga que un modelo de SOS no es un dato oficial.
  SOS.pieCompartido = (capa) => {
    const a = SOS.atribucionDe(capa);
    const lineas = [a ? `Fuente: ${a} · sosgalapagos.org` : 'Fuente: sosgalapagos.org'];
    // Si la «fuente» vieja ya lo dice («… no es una delimitación oficial»), no se repite.
    if (SOS.esModeloSOS(capa) && !/\bno es\b[^.]*\boficial|\bno oficial/i.test(a)) lineas.push('Modelo de SOS Galápagos, no es un dato oficial.');
    return lineas.join('\n');
  };
  // Nombre legible y enlace de una licencia («CC-BY-4.0» → «CC BY 4.0»). Devuelve HTML.
  const LICENCIAS = {
    'CC-BY-4.0': ['CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/deed.es'],
    'CC0-1.0': ['CC0 1.0', 'https://creativecommons.org/publicdomain/zero/1.0/deed.es'],
    'ODbL-1.0': ['ODbL 1.0', 'https://opendatacommons.org/licenses/odbl/1-0/'],
  };
  SOS.licenciaHtml = (id, url) => {
    if (!id) return '';
    const [nombre, enlace] = LICENCIAS[id] || [id, ''];
    const destino = url || enlace;
    return destino ? `<a href="${SOS.escapar(destino)}" target="_blank" rel="noopener license">${SOS.escapar(nombre)}</a>` : SOS.escapar(nombre);
  };

  // ── Cola de reportes sin señal (IndexedDB) ────────────────────────────────
  const BD = 'sos-cola';
  function abrir() {
    return new Promise((ok, mal) => {
      const p = indexedDB.open(BD, 1);
      p.onupgradeneeded = () => p.result.createObjectStore('reportes', { autoIncrement: true });
      p.onsuccess = () => ok(p.result);
      p.onerror = () => mal(p.error);
    });
  }
  function operar(modo, fn) {
    return abrir().then(
      (bd) =>
        new Promise((ok, mal) => {
          const t = bd.transaction('reportes', modo);
          const r = fn(t.objectStore('reportes'));
          t.oncomplete = () => ok(r && r.result);
          t.onerror = () => mal(t.error);
        }),
    );
  }
  SOS.cola = {
    guardar: (campos) => operar('readwrite', (s) => s.add(campos)),
    contar: () => operar('readonly', (s) => s.count()).catch(() => 0),
    async enviarPendientes() {
      const pendientes = await operar('readonly', (s) => {
        const lista = [];
        const c = s.openCursor();
        c.onsuccess = () => {
          if (c.result) { lista.push([c.result.key, c.result.value]); c.result.continue(); }
        };
        return { get result() { return lista; } };
      }).catch(() => []);
      let enviados = 0;
      for (const [clave, campos] of pendientes) {
        try {
          const r = await SOS.enviarReporte(campos);
          // Si el servidor lo rechaza por los datos, no tiene sentido reintentar.
          if (r.ok || (r.status >= 400 && r.status < 500 && r.status !== 429)) {
            await operar('readwrite', (s) => s.delete(clave));
            if (r.ok) enviados++;
          }
        } catch (e) { break; } // sigue sin señal
      }
      return enviados;
    },
  };

  // `limiteMs`: si el servidor no empieza a responder en ese tiempo, se corta (AbortError) y quien
  // llama lo guarda en la cola. Solo lo usa el envío a mano; la cola espera lo que haga falta, para
  // que una foto con señal lenta pero viva llegue. El límite se quita en cuanto llegan las cabeceras.
  // Si el servidor sí lo había recibido, el reenvío no lo duplica (reglas.crear_reporte).
  SOS.enviarReporte = async (campos, limiteMs) => {
    const cuerpo = new FormData();
    for (const [k, v] of Object.entries(campos)) {
      if (v == null || v === '') continue;
      if (v instanceof Blob) cuerpo.append(k, v, 'foto.jpg'); else cuerpo.append(k, v);
    }
    const corte = limiteMs && window.AbortController ? new AbortController() : null;
    const reloj = corte ? setTimeout(() => corte.abort(), limiteMs) : null;
    try {
      return await fetch(SOS.cfg.reportar || '/riesgos/reportar/', {
        method: 'POST', body: cuerpo, headers: { 'X-CSRFToken': SOS.galleta('csrftoken') },
        signal: corte ? corte.signal : undefined,
      });
    } finally { clearTimeout(reloj); }
  };

  window.addEventListener('online', () => SOS.cola.enviarPendientes());
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/riesgos/sw.js', { scope: '/riesgos/' }).catch(() => {});
      SOS.cola.enviarPendientes();
    });
  }
})();

/* Compartir un reporte o un elemento de una capa: el menú del teléfono si existe; si no, copia
   el enlace y ofrece WhatsApp. Lo de una capa («data-capa») sale con su fuente y, si es un
   modelo de SOS, con el aviso de que no es un dato oficial. */
document.addEventListener('click', async (e) => {
  const boton = e.target.closest('[data-compartir]');
  if (!boton) return;
  const url = new URL(boton.dataset.url || '/riesgos/?r=' + encodeURIComponent(boton.dataset.compartir), location.origin).href;
  let texto = boton.dataset.texto || boton.dataset.titulo || '';
  const SOS = window.SOS;
  if (boton.dataset.capa && SOS.capas && SOS.capas.capa) {
    const capa = SOS.capas.capa(boton.dataset.capa);
    if (capa) texto = [texto, SOS.pieCompartido(capa)].filter(Boolean).join('\n');
  }
  if (navigator.share) {
    try { await navigator.share({ title: boton.dataset.titulo, text: texto, url }); } catch (err) { /* la persona cerró el menú */ }
    return;
  }
  const aviso = boton.parentElement.querySelector('.ficha-compartido');
  try { await navigator.clipboard.writeText(url); } catch (err) { /* sin permiso: queda el enlace de WhatsApp */ }
  if (aviso) {
    aviso.querySelector('[data-whatsapp]').href = 'https://wa.me/?text=' + encodeURIComponent(texto + ' ' + url);
    aviso.hidden = false;
  }
});
