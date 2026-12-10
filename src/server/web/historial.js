import { $, esc, esOk, hora, num, pasaFiltro, pedirHistorial, resultado, segundos, sellos } from './util.js';

const filas = $('hist-filas');
const MAX_EVENTOS = 200;
const orden = { col: 'ts', asc: false };
let tipo = 'piezas';
let piezas = [];
let eventos = [];

const filtro = () => ({ q: $('hist-q').value, r: $('hist-r').value, dia: $('hist-dia').value });
const valor = (p, col) => (col === 'ms' ? Number(p.ms) || 0 : col === 'resultado' ? resultado(p) : String(p[col] ?? ''));

function visibles() {
  const f = filtro();
  const signo = orden.asc ? 1 : -1;
  return piezas.filter(p => pasaFiltro(p, f)).sort((a, b) => {
    const x = valor(a, orden.col), y = valor(b, orden.col);
    return x < y ? -signo : x > y ? signo : 0;
  });
}

function llenarResultados(elegido) {
  const tipos = [...new Set([...piezas.filter(p => !esOk(p)).map(resultado), elegido])].filter(r => r && r !== 'OK' && r !== 'NOK').sort();
  $('hist-r').innerHTML = [['', 'Todas'], ['OK', 'Buenas'], ['NOK', 'Malas'], ...tipos.map(r => [r, r])]
    .map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('');
  $('hist-r').value = elegido;
}
const enlace = p => `#pieza/${encodeURIComponent(p.pieza)}`;

function pintarEventos() {
  const { q, dia } = filtro();
  const lista = eventos.filter(e => (!dia || String(e.ts).startsWith(dia)) && `${hora(e.ts)} ${e.texto}`.toLowerCase().includes(q.trim().toLowerCase())).reverse();
  $('ev-filas').innerHTML = lista.map(e =>
    `<tr class="${e.nivel === 'WARN' || e.nivel === 'ERROR' ? 'mal' : ''}"><td>${esc(hora(e.ts))}</td><td>${esc(e.texto)}</td></tr>`).join('');
  $('hist-count').textContent = `${lista.length} de ${eventos.length}`;
}

function pintar() {
  const conPiezas = tipo === 'piezas';
  const f = filtro();
  $('hist-tipo').querySelectorAll('button').forEach(b => b.classList.toggle('activo', b.dataset.v === tipo));
  ['tabla-piezas', 'hist-r', 'hist-csv'].forEach(id => $(id).classList.toggle('oculto', !conPiezas));
  $('tabla-eventos').classList.toggle('oculto', conPiezas);
  $('hist-limpiar').classList.toggle('oculto', !(f.q || f.dia || (conPiezas && f.r)));
  if (!conPiezas) return pintarEventos();
  $('hist-cab').querySelectorAll('button').forEach(b =>
    b.parentElement.setAttribute('aria-sort', b.dataset.o !== orden.col ? 'none' : orden.asc ? 'ascending' : 'descending'));
  const lista = visibles();
  filas.innerHTML = lista.map(p =>
    `<tr data-href="${esc(enlace(p))}"><td>${esc(hora(p.ts))}</td><td><a href="${esc(enlace(p))}">${esc(p.pieza)}</a></td>` +
    `<td><span class="etiqueta ${esOk(p) ? 'ok' : 'nok'}">${esc(resultado(p))}</span></td>` +
    `<td>${esc(p.serie || '—')}</td><td>${segundos(p.ms)}</td></tr>`).join('');
  $('hist-count').textContent = `${lista.length} de ${piezas.length}`;
}

export async function recargar() {
  const nuevas = await pedirHistorial();
  if (!nuevas) return;
  piezas = nuevas;
  llenarResultados($('hist-r').value);
  pintar();
}

export function filtrarPor(params) {
  tipo = params.get('tipo') === 'eventos' ? 'eventos' : 'piezas';
  $('hist-q').value = params.get('q') || '';
  $('hist-dia').value = params.get('dia') || '';
  llenarResultados(params.get('r') || '');
  pintar();
}

export function ponerEventos(lista) {
  eventos = lista.slice(-MAX_EVENTOS);
  if (tipo === 'eventos') pintar();
}

export function nuevoEvento(ev) {
  ponerEventos([...eventos, ev]);
}

function miniatura(url, texto, grande) {
  const b = document.createElement('button');
  b.type = 'button';
  b.innerHTML = `<img src="${esc(url)}" alt=""><span>${esc(texto)}</span>`;
  b.onclick = () => {
    grande.src = url;
    b.parentElement.querySelectorAll('button').forEach(x => x.classList.toggle('actual', x === b));
  };
  return b;
}

export async function abrirFicha(id) {
  if (!piezas.some(p => p.pieza === id)) await recargar();
  const p = piezas.find(x => x.pieza === id);
  const lista = visibles();
  const pos = lista.findIndex(x => x.pieza === id);
  $('ficha-pos').textContent = pos < 0 ? '' : `${pos + 1} de ${lista.length}`;
  [['ficha-ant', lista[pos - 1]], ['ficha-sig', pos < 0 ? null : lista[pos + 1]]].forEach(([b, otra]) => {
    $(b).disabled = !otra;
    $(b).onclick = () => { location.hash = enlace(otra); };
  });
  const grande = $('ficha-grande');
  const res = $('ficha-res');
  $('ficha-titulo').textContent = p ? p.pieza : `Pieza ${id}: no encontrada`;
  res.textContent = p ? resultado(p) : '';
  res.className = `etiqueta ${p ? (esOk(p) ? 'ok' : 'nok') : ''}`;
  $('ficha-datos').textContent = p ? `${hora(p.ts)} · serie ${p.serie || '—'} · confianza ${num(p.conf || 0, 2)} · ${segundos(p.ms)}` : '';
  const vistas = p ? (p.detalle || []).slice().sort((a, b) => a.paso - b.paso).filter(v => v.url) : [];
  const minis = vistas.map(v => miniatura(v.url, [`${Number(v.angulo).toFixed(0)}°`, ...sellos(v)].join(' · '), grande));
  if (p && p.disco_url) minis.unshift(miniatura(p.disco_url, 'Disco', grande));
  $('ficha-minis').replaceChildren(...minis);
  grande.classList.toggle('oculto', !minis.length);
  if (minis.length) minis[0].click(); else grande.removeAttribute('src');
}

$('hist-tipo').onclick = e => {
  const b = e.target.closest('button');
  if (b) { tipo = b.dataset.v; pintar(); }
};
$('hist-q').oninput = $('hist-r').onchange = $('hist-dia').onchange = pintar;
$('hist-limpiar').onclick = () => filtrarPor(new URLSearchParams({ tipo }));
$('hist-cab').onclick = e => {
  const b = e.target.closest('button');
  if (!b) return;
  orden.asc = b.dataset.o === orden.col ? !orden.asc : !['ts', 'ms'].includes(b.dataset.o);
  orden.col = b.dataset.o;
  pintar();
};
window.addEventListener('keydown', e => {
  const salto = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
  if (!salto || $('p-pieza').classList.contains('oculto')) return;
  const minis = [...$('ficha-minis').children];
  const otra = minis[minis.findIndex(b => b.classList.contains('actual')) + salto];
  if (otra) { otra.click(); e.preventDefault(); }
});
document.querySelectorAll('button.foto').forEach(b => {
  b.onclick = () => (document.fullscreenElement ? document.exitFullscreen() : b.requestFullscreen?.());
});
filas.onclick = e => {
  const tr = e.target.closest('tr');
  if (tr) location.hash = tr.dataset.href;
};
$('ficha-imprimir').onclick = () => window.print();
$('hist-csv').onclick = () => {
  const cab = ['ts', 'pieza', 'clase', 'clase_txt', 'faltan', 'serie', 'conf', 'vistas', 'ms'];
  const csv = [cab.join(','), ...visibles().map(p => cab.map(c => JSON.stringify(p[c] ?? '')).join(','))].join('\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  a.download = 'historial.csv';
  a.click();
};

export function alTerminarPieza() {
  if (!$('p-historial').classList.contains('oculto')) recargar();
}

llenarResultados('');
