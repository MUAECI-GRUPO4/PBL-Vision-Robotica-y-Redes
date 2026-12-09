import { esc, esOk, hora, pedirHistorial } from './util.js';

const $ = id => document.getElementById(id);
const filas = $('hist-filas');
const filtro = $('hist-filtro');
const vista = { resultado: '', horas: '' };
let piezas = [];

function pasaFiltro(p) {
  const r = vista.resultado;
  if (r === 'NOK' ? esOk(p) : r && p.clase_txt !== r) return false;
  if (vista.horas) {
    const d = new Date(p.ts);
    const desde = vista.horas === 'hoy' ? new Date().setHours(0, 0, 0, 0) : Date.now() - Number(vista.horas) * 3600000;
    if (d.getTime() < desde) return false;
  }
  const q = filtro.value.trim().toLowerCase();
  return !q || `${p.pieza} ${p.serie} ${p.clase_txt} ${p.faltan}`.toLowerCase().includes(q);
}

function pintar() {
  const lista = piezas.filter(pasaFiltro);
  filas.innerHTML = lista.map(p =>
    `<tr data-id="${esc(p.pieza)}"><td>${esc(hora(p.ts))}</td><td>${esc(p.pieza)}</td>` +
    `<td><span class="tag ${esOk(p) ? 'ok' : 'nok'}">${esc(p.clase_txt || p.clase)}</span></td>` +
    `<td>${esc(p.faltan || '—')}</td><td>${esc(p.serie || '—')}</td><td>${Number(p.conf || 0).toFixed(2)}</td>` +
    `<td>${esc(p.vistas ?? '—')}</td><td>${esc(p.ms ?? '—')}</td></tr>`).join('');
  $('hist-count').textContent = `${lista.length} / ${piezas.length}`;
}

export async function recargar() {
  const nuevas = await pedirHistorial();
  if (nuevas) { piezas = nuevas; pintar(); }
}

function miniatura(url, texto, grande) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'vista-item';
  b.innerHTML = `<img src="${esc(url)}" alt="${esc(texto)}"><span class="ang">${esc(texto)}</span>`;
  b.onclick = () => { grande.src = url; };
  return b;
}

export async function abrirFicha(id) {
  if (!piezas.some(p => p.pieza === id)) await recargar();
  const p = piezas.find(x => x.pieza === id);
  const grande = $('ficha-grande');
  if (!p) {
    $('ficha-titulo').textContent = `Pieza ${id}: no encontrada`;
    $('ficha-res').textContent = '—';
    $('ficha-res').className = 'tag';
    $('ficha-datos').replaceChildren();
    $('ficha-minis').replaceChildren();
    grande.removeAttribute('src');
    grande.classList.add('oculto');
    return;
  }
  const vistas = (p.detalle || []).slice().sort((a, b) => a.paso - b.paso).filter(v => v.url);
  $('ficha-titulo').textContent = p.pieza;
  const res = $('ficha-res');
  res.textContent = p.clase_txt || p.clase;
  res.className = `tag ${esOk(p) ? 'ok' : 'nok'}`;
  const datos = [['Fin', hora(p.ts)], ['Ciclo', p.ciclo], ['Serie', p.serie || '—'], ['Faltan', p.faltan || '—'],
    ['Confianza', Number(p.conf || 0).toFixed(2)], ['Vistas', p.vistas], ['Giro total', `${p.giro_total ?? '—'}°`], ['Duración', `${p.ms ?? '—'} ms`]];
  $('ficha-datos').innerHTML = datos.map(([k, v]) => `<div class="meta-celda"><span>${k}</span><strong>${esc(v)}</strong></div>`).join('');
  const minis = vistas.map(v => miniatura(v.url, `${v.paso} · ${Number(v.angulo).toFixed(0)}° · f00 ${Number(v.f00).toFixed(2)} f01 ${Number(v.f01).toFixed(2)}`, grande));
  if (p.disco_url) minis.push(miniatura(p.disco_url, 'disco', grande));
  $('ficha-minis').replaceChildren(...minis);
  const inicial = (vistas[0] || {}).url || p.disco_url || '';
  if (inicial) grande.src = inicial; else grande.removeAttribute('src');
  grande.classList.toggle('oculto', !inicial);
}

function activar(contenedor, clave, atributo) {
  contenedor.onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    vista[clave] = b.dataset[atributo];
    contenedor.querySelectorAll('button').forEach(x => x.classList.toggle('activo', x === b));
    pintar();
  };
}
activar($('hist-resultado'), 'resultado', 'v');
activar($('hist-tiempo'), 'horas', 'h');
filtro.oninput = pintar;
filas.onclick = e => {
  const tr = e.target.closest('tr');
  if (tr) location.hash = `#pieza/${encodeURIComponent(tr.dataset.id)}`;
};
$('ficha-imprimir').onclick = () => window.print();
$('hist-csv').onclick = () => {
  const cab = ['ts', 'pieza', 'clase', 'clase_txt', 'faltan', 'serie', 'conf', 'vistas', 'ms'];
  const csv = [cab.join(','), ...piezas.filter(pasaFiltro).map(p => cab.map(c => JSON.stringify(p[c] ?? '')).join(','))].join('\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'historial.csv';
  a.click();
};

export function alTerminarPieza() {
  if (!$('p-historial').classList.contains('oculto')) recargar();
}
