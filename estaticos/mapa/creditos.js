/* SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
   Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito. */
/* Página «Créditos de los datos» (/riesgos/creditos/). Lee lo que publica /mapas:
     creditos.json  instituciones, personas y comunidad, cada una con las capas que aporta
                    (contrato de créditos v1; ya viene filtrado por consentimiento)
     capas.json     cada capa con sus «creditos», su «atribucion» y su «licencia»
   Cada capa tiene su ancla (#<id de capa>): a ella llevan los enlaces «Créditos» del panel,
   de la ficha y de las descargas. Cada entrada tiene la suya (#credito-<id>).
   Si creditos.json todavía no existe, se muestra un aviso y la lista de capas con su fuente. */
(function () {
  'use strict';
  const SOS = window.SOS, cfg = SOS.cfg, x = SOS.escapar, base = cfg.capasUrl;
  const caja = document.getElementById('creditos');
  const TIPOS = [['institucion', 'Instituciones'], ['persona', 'Personas'], ['comunidad', 'Comunidad']];
  const ROLES = { autoria: 'Autoría', fuente: 'Fuente', foto: 'Foto', modelo: 'Modelo', insumo: 'Insumo' };
  const anclaEntrada = (id) => 'credito-' + id;

  const traer = (url) => fetch(url, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); });

  // El nombre de una persona se muestra solo con su consentimiento. El archivo ya llega filtrado;
  // si aun así trae un consentimiento que no lo permite, se usa «mostrar_como».
  function nombreDe(e) {
    if (e.tipo === 'persona') {
      const c = e.consentimiento;
      const puede = !c || (c.estado === 'si' && c.alcance === 'nombre');
      return (puede && e.nombre) || e.mostrar_como || 'Una persona colaboradora';
    }
    return e.nombre || e.mostrar_como || e.cita_corta || e.id;
  }
  const enlaceExterno = (url, texto) => (url && /^https?:\/\//.test(url) ? `<a href="${x(url)}" target="_blank" rel="noopener">${x(texto)} ↗</a>` : '');

  function pintarEntrada(e, porId, titulos) {
    let h = `<article class="credito" id="${x(anclaEntrada(e.id))}"><h3>${x(nombreDe(e))}</h3>`;
    const sub = []; // en HTML
    if (ROLES[e.rol]) sub.push(x(ROLES[e.rol]));
    const inst = e.institucion && porId[e.institucion];
    if (inst) sub.push(`<a href="#${x(anclaEntrada(inst.id))}">${x(nombreDe(inst))}</a>`);
    if (sub.length) h += `<p class="credito-rol">${sub.join(' · ')}</p>`;
    const cita = e.cita_larga || e.cita_corta;
    if (cita) h += `<p class="credito-cita">${x(cita)}</p>`;
    const personas = (e.personas || []).map((id) => porId[id]).filter(Boolean);
    if (personas.length) h += `<p class="credito-personas">Con ${personas.map((p) => `<a href="#${x(anclaEntrada(p.id))}">${x(nombreDe(p))}</a>`).join(', ')}.</p>`;
    const meta = [];
    const licencia = SOS.licenciaHtml(e.licencia, e.licencia_url);
    if (licencia) meta.push('Licencia: ' + licencia);
    const web = enlaceExterno(e.url, 'Sitio web');
    if (web) meta.push(web);
    if (meta.length) h += `<p class="credito-meta">${meta.join(' · ')}</p>`;
    const capas = (e.capas || []).filter((c) => c && c.id);
    if (capas.length) {
      h += `<p class="credito-capas"><span>${capas.length === 1 ? 'Capa' : 'Capas'}:</span> ${capas.map((c) => (titulos.has(c.id)
        ? `<a href="#${x(c.id)}">${x(c.titulo || titulos.get(c.id))}</a>`
        : x(c.titulo || c.id))).join(', ')}</p>`;
    }
    return h + '</article>';
  }

  function pintarCapas(manifiesto, porId) {
    let h = '<h2 class="seccion-titulo creditos-seccion">Capa por capa</h2>';
    const vistas = new Set(); // un id solo puede tener un ancla
    for (const g of manifiesto.grupos || []) {
      let filas = '';
      for (const c of g.capas || []) {
        if (!c.id || vistas.has(c.id)) continue;
        vistas.add(c.id);
        const atribucion = SOS.atribucionDe(c), licencia = SOS.licenciaHtml(c.licencia);
        const quienes = (Array.isArray(c.creditos) ? c.creditos : []).map((k) => {
          const texto = k.nombre || k.cita_corta || k.id;
          const rol = ROLES[k.rol] ? ` <i>(${x(ROLES[k.rol].toLowerCase())})</i>` : '';
          return (porId[k.id] ? `<a href="#${x(anclaEntrada(k.id))}">${x(texto)}</a>` : x(texto)) + rol;
        });
        filas += `<li id="${x(c.id)}" class="credito-capa"><b>${x(c.titulo || c.id)}</b>`;
        if (atribucion) filas += `<small>${x(atribucion)}</small>`;
        if (quienes.length) filas += `<small>Créditos: ${quienes.join(' · ')}</small>`;
        filas += `<small>${licencia ? 'Licencia: ' + licencia + ' · ' : ''}<a href="${x((cfg.mapa || '/riesgos/') + '?capa=' + encodeURIComponent(c.id))}">Ver en el mapa</a></small></li>`;
      }
      if (filas) h += `<h3 class="descarga-grupo creditos-grupo">${x(g.titulo || '')}</h3><ul class="lista creditos-capas">${filas}</ul>`;
    }
    return h;
  }

  function irAlAncla() {
    for (const v of caja.querySelectorAll('.resaltado')) v.classList.remove('resaltado');
    let id = '';
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { return; }
    const destino = id && document.getElementById(id);
    if (!destino || !caja.contains(destino)) return;
    destino.classList.add('resaltado');
    destino.scrollIntoView({ block: 'start' });
  }

  async function iniciar() {
    const { v } = await SOS.versionDeMapas();
    const [manifiesto, creditos] = await Promise.all([
      traer(base + 'capas.json').catch(() => null),
      traer(base + 'creditos.json' + v).catch(() => null),
    ]);
    const entradas = creditos && Array.isArray(creditos.entradas) ? creditos.entradas.filter((e) => e && e.id) : [];
    const porId = Object.fromEntries(entradas.map((e) => [e.id, e]));
    const titulos = new Map(((manifiesto && manifiesto.grupos) || []).flatMap((g) => (g.capas || []).map((c) => [c.id, c.titulo])));
    let h = '';
    if (entradas.length || (creditos && creditos.comunidad)) {
      if (creditos.generado) h += `<p class="capas-version">Créditos actualizados: <b>${x(creditos.generado)}</b></p>`;
      for (const [tipo, titulo] of TIPOS) {
        const deEste = entradas.filter((e) => e.tipo === tipo);
        const parrafo = tipo === 'comunidad' && creditos.comunidad ? `<p class="credito-cita">${x(creditos.comunidad)}</p>` : '';
        if (!deEste.length && !parrafo) continue;
        h += `<h2 class="seccion-titulo creditos-seccion">${x(titulo)}</h2>${parrafo}<div class="creditos-lista">${deEste.map((e) => pintarEntrada(e, porId, titulos)).join('')}</div>`;
      }
    } else {
      h += '<p class="vacio">La lista de instituciones y personas todavía no está publicada. Mientras tanto, cada capa muestra su fuente.</p>';
    }
    if (manifiesto) h += pintarCapas(manifiesto, porId);
    else if (!entradas.length) throw new Error('sin datos');
    caja.innerHTML = h;
    caja.removeAttribute('aria-busy');
    irAlAncla();
    window.addEventListener('hashchange', irAlAncla);
  }
  iniciar().catch(() => {
    caja.innerHTML = '<p class="vacio">No se pudieron cargar los créditos. Revisa tu señal y vuelve a intentarlo en un momento.</p>';
    caja.removeAttribute('aria-busy');
  });
})();
