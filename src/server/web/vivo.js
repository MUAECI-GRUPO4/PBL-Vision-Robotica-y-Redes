import { $, esc, esOk, resultado, sellos } from './util.js';

const VISTAS = 24;
const CIFRAS = 9;
let piezaId = null;
let vistas = [];
let fin = null;
let fijada = -1;

const botones = Array.from({ length: VISTAS }, (_, i) => {
  const b = document.createElement('button');
  b.type = 'button';
  b.setAttribute('aria-label', `Vista ${i + 1}`);
  b.onclick = () => { fijada = i === vistas.length - 1 ? -1 : i; pintar(); };
  $('progreso').append(b);
  return b;
});

function marca(nombre, rotulo, vista, valor) {
  const falta = fin && String(fin.faltan || '').split(/[\s,]+/).includes(nombre);
  const bien = !falta && (vista || (fin && esOk(fin)));
  const texto = falta ? (nombre === 'serie' && valor) || '✗' : bien ? valor || '✓' : '…';
  return `<div class="${falta ? 'no' : bien ? 'si' : ''}"><span>${rotulo}</span><b>${esc(texto)}</b></div>`;
}

function pintar() {
  const n = vistas.length;
  const actual = fijada >= 0 ? fijada : n - 1;
  botones.forEach((b, i) => {
    b.disabled = i >= n;
    b.className = i === actual ? 'actual' : i < n ? 'hecha' : '';
  });

  const url = actual >= 0 ? vistas[actual].url : '';
  if (url) $('foto').src = url; else $('foto').removeAttribute('src');
  $('foto').classList.toggle('oculto', !url);

  const v = $('veredicto');
  v.className = `veredicto ${fin ? (esOk(fin) ? 'ok' : 'nok') : ''}`;
  if (fin) v.innerHTML = esOk(fin) ? 'OK' : `NOK<small>${esc(resultado(fin))}</small>`;
  else v.innerHTML = piezaId ? `Girando<small>vista ${n} de ${VISTAS}</small>` : 'Esperando pieza';

  const serie = (fin && fin.serie) || (vistas.find(x => x.coinc >= CIFRAS) || {}).serie;
  $('marcas').innerHTML = ['00', '01'].map(s => marca(s, s, vistas.some(x => sellos(x).includes(s)))).join('') +
    marca('serie', 'Serie', Boolean(serie), serie);
}

export function nuevaPieza(id) {
  piezaId = id;
  vistas = [];
  fin = null;
  fijada = -1;
  pintar();
}

export function nuevaVista(v) {
  if (v.pieza && v.pieza !== piezaId) nuevaPieza(v.pieza);
  if (vistas.length >= VISTAS) return;
  vistas.push(v);
  pintar();
}

export function terminarPieza(ev) {
  if (ev.pieza !== piezaId) nuevaPieza(ev.pieza);
  fin = ev;
  pintar();
}

pintar();
