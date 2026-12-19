/* SOS Galápagos · © 2026 Universidad San Francisco de Quito (USFQ) · Autor: Julián Maya <jamaya@usfq.edu.ec>
   Licencia Apache 2.0 (ver LICENSE y NOTICE): puede reutilizarse dando crédito. */
/* «Irrelevante» en «Ayúdanos a ubicar»: un toque y el elemento se le quita de la vista a quien lo marcó.
   El servidor guarda la marca y lo saca de la cola para todos cuando lo marca coordinación o
   MARCAS_IRRELEVANTE personas (hoy, una; reportes/reglas.py, marcar_irrelevante). Nunca se borra
   nada: coordinación lo devuelve desde el admin. */
(function () {
  'use strict';
  const CLAVE = 'sos-irrelevantes';
  const lista = document.querySelector('[data-irrelevantes]');
  if (!lista) return;

  const leer = () => { try { return JSON.parse(localStorage.getItem(CLAVE) || '[]'); } catch (e) { return []; } };
  const guardar = (ids) => { try { localStorage.setItem(CLAVE, JSON.stringify(ids.slice(-500))); } catch (e) { /* sin almacenamiento */ } };
  const galleta = (nombre) => (document.cookie.split('; ').find((c) => c.startsWith(nombre + '=')) || '').split('=')[1] || '';

  const ocultas = new Set(leer());
  lista.querySelectorAll('li[data-id]').forEach((li) => { if (ocultas.has(li.dataset.id)) li.hidden = true; });

  lista.addEventListener('click', (e) => {
    const boton = e.target.closest('[data-irrelevante]');
    if (!boton) return;
    const li = boton.closest('li[data-id]');
    li.hidden = true;  // al momento, sin esperar al servidor
    ocultas.add(li.dataset.id);
    guardar([...ocultas]);
    fetch(boton.dataset.irrelevante, { method: 'POST', headers: { 'X-CSRFToken': galleta('csrftoken') }, credentials: 'same-origin' })
      .catch(() => { /* sin señal: queda oculta para esta persona; no cuenta como marca */ });
  });
})();
