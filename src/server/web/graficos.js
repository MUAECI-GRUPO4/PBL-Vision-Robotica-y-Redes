import { $, diaDe, enlaceHistorial, esc, esOk, num, pedirHistorial, resultado, segundos } from './util.js';

const ALTO = 220, BASE = 192;
const MUESTRAS = 121, CADA_MS = 500;
const EJE_MAX = { '°/s': 150, '%': 100 };
const PASO = { LIBRE: 0, EN_POSICION: 1, MOVIENDO: 2, APILANDO: 3 };

let piezas = [];
let muestras = [];
let vel = { valor: null, unidad: 'm/s', ejes: null, unidadEjes: '°/s' };

const svg = (w, dentro, nombre) => `<svg viewBox="0 0 ${w} ${ALTO}" role="img" aria-label="${nombre}">${dentro}</svg>`;
const esHoy = p => String(p.ts).startsWith(diaDe(new Date()));

export function paso(fase) {
  const n = PASO[fase] ?? -1;
  [...$('pasos').children].forEach((li, i) => { li.className = i === n ? 'activo' : i < n ? 'hecho' : ''; });
}

export function velocidad(ev) {
  const seis = a => (Array.isArray(a) && a.length === 6 ? a.map(x => Math.abs(Number(x))) : null);
  const v = seis(ev && ev.v), vp = seis(ev && ev.vp);
  const tcp = ev && typeof ev.tcp === 'number' ? ev.tcp : null;
  const unidad = !ev ? vel.unidad : tcp === null ? '°/s' : 'm/s';
  if (unidad !== vel.unidad) muestras = [];
  vel = { valor: tcp ?? (v ? Math.max(...v) : null), unidad, ejes: vp || v, unidadEjes: vp ? '%' : '°/s' };
  const ov = ev && typeof ev.ov === 'number' && ev.ov !== 100 ? ` al ${ev.ov} %` : '';
  $('vel-titulo').textContent = (unidad === 'm/s' ? 'Velocidad del robot' : 'Velocidad del eje más rápido') + ov;
}

const conUnidad = v => (vel.unidad === 'm/s' ? num(v, 2) : num(v, 0)) + ` ${vel.unidad}`;

function svgVelocidad(w) {
  const top = [0.5, 1, 1.5, 2, 3, 5, 10, 20, 50, 100, 200, 500].find(t => t >= Math.max(0, ...muestras.map(m => m ?? 0))) || 1000;
  const x = i => 36 + (i + MUESTRAS - muestras.length) * (w - 44) / (MUESTRAS - 1);
  const y = v => BASE - v / top * (BASE - 14);
  const eje = [0, top / 2, top].map(v => `<line class="eje" x1="36" x2="${w - 8}" y1="${y(v)}" y2="${y(v)}"/><text x="0" y="${y(v) + 5}">${String(v).replace('.', ',')}</text>`).join('');
  let d = '';
  muestras.forEach((m, i) => { if (m !== null) d += `${d && muestras[i - 1] !== null ? 'L' : 'M'}${x(i)} ${y(m)}`; });
  const zonas = muestras.map((m, i) => m === null ? '' :
    `<rect class="zona" x="${x(i) - 3}" y="0" width="${(w - 44) / (MUESTRAS - 1) + 1}" height="${BASE}" data-tip="${conUnidad(m)}"/>`).join('');
  return svg(w, `${eje}<path class="linea" d="${d}"/><text x="36" y="${ALTO - 6}">−60 s</text><text x="${w - 8}" y="${ALTO - 6}" text-anchor="end">ahora</text>${zonas}`, 'Velocidad de los últimos 60 segundos');
}

function pintarVelocidad() {
  const w = $('g-vel').clientWidth;
  if (!w) return;
  $('vel-valor').textContent = vel.valor === null ? '—' : conUnidad(vel.valor);
  $('g-vel').innerHTML = svgVelocidad(w);
  $('g-ejes').innerHTML = Array.from({ length: 6 }, (_, i) => {
    const e = vel.ejes ? vel.ejes[i] : null;
    const ancho = e === null ? 0 : Math.min(100, e / EJE_MAX[vel.unidadEjes] * 100);
    return `<span>A${i + 1}</span><i><u style="width:${ancho}%"></u></i><b>${e === null ? '—' : `${num(e, 0)} ${vel.unidadEjes}`}</b>`;
  }).join('');
}

function svgHoras(w) {
  const ahora = new Date().setMinutes(0, 0, 0);
  const horas = Array.from({ length: 8 }, (_, i) => ({ t: ahora - (7 - i) * 3600000, ok: 0, nok: 0 }));
  for (const p of piezas) {
    const t = new Date(p.ts).getTime();
    const c = horas.find(h => t >= h.t && t < h.t + 3600000);
    if (c) c[esOk(p) ? 'ok' : 'nok']++;
  }
  const max = Math.max(...horas.map(h => h.ok + h.nok));
  if (!max) return '<p>Sin piezas</p>';
  const p = w / 8, b = Math.min(28, p - 8), u = (BASE - 26) / max;
  return svg(w, `<line class="eje" x1="0" x2="${w}" y1="${BASE}" y2="${BASE}"/>` + horas.map((h, i) => {
    const x = i * p + (p - b) / 2, g = h.ok * u, m = h.nok * u;
    const total = h.ok + h.nok;
    const hueco = g && m ? 2 : 0;
    const etiqueta = `${String(new Date(h.t).getHours()).padStart(2, '0')}h`;
    return `<rect class="buena" x="${x}" y="${BASE - g}" width="${b}" height="${g}"/>` +
      `<rect class="mala" x="${x}" y="${BASE - g - m}" width="${b}" height="${Math.max(0, m - hueco)}"/>` +
      (total ? `<text class="num" x="${x + b / 2}" y="${BASE - g - m - 6}" text-anchor="middle">${total}</text>` : '') +
      `<text x="${x + b / 2}" y="${ALTO - 6}" text-anchor="middle">${etiqueta}</text>` +
      `<a href="${esc(enlaceHistorial({ q: `${diaDe(new Date(h.t))} ${etiqueta.slice(0, 2)}:` }))}" aria-label="${etiqueta}: ${h.ok} buenas, ${h.nok} malas">` +
      `<rect class="zona" x="${i * p}" y="0" width="${p}" height="${BASE}" data-tip="${etiqueta}: ${h.ok} buenas, ${h.nok} malas"/></a>`;
  }).join(''), 'Piezas por hora');
}

function svgDefectos(w) {
  const cuenta = {};
  for (const p of piezas) if (esHoy(p) && !esOk(p)) cuenta[resultado(p)] = (cuenta[resultado(p)] || 0) + 1;
  const filas = Object.entries(cuenta).sort((a, b) => b[1] - a[1]);
  if (!filas.length) return '<p>Ninguno</p>';
  const alto = Math.min(52, ALTO / filas.length);
  return svg(w, filas.map(([nombre, n], i) => {
    const largo = n / filas[0][1] * (w - 40);
    return `<a href="${esc(enlaceHistorial({ r: nombre, dia: diaDe(new Date()) }))}"><rect class="zona" x="0" y="${i * alto}" width="${w}" height="${alto}"/><text x="0" y="${i * alto + 14}">${esc(nombre)}</text><rect class="mala" x="0" y="${i * alto + 20}" width="${largo}" height="10" rx="2"/>` +
      `<text class="num" x="${largo + 10}" y="${i * alto + 30}">${n}</text></a>`;
  }).join(''), 'Defectos de hoy');
}

function pintarPiezas() {
  const hoy = piezas.filter(esHoy);
  $('n-piezas').textContent = hoy.length;
  const malas = hoy.filter(p => !esOk(p)).length;
  $('n-malas').textContent = malas;
  const dia = diaDe(new Date());
  $('ver-piezas').href = enlaceHistorial({ dia });
  $('ver-malas').href = enlaceHistorial({ r: 'NOK', dia });
  const conTiempo = hoy.filter(p => p.ms > 0);
  const media = conTiempo.reduce((s, p) => s + p.ms, 0) / conTiempo.length;
  const ultimaHora = piezas.filter(p => Date.now() - new Date(p.ts) < 3600000).length;
  $('cifras').innerHTML = [['Piezas hoy', hoy.length], ['Buenas', hoy.length ? `${num(100 * (hoy.length - malas) / hoy.length, 0)} %` : '—'],
    ['Duración media', segundos(media)], ['Última hora', ultimaHora]].map(([t, v]) => `<div><b>${v}</b><span>${t}</span></div>`).join('');
  const w = $('g-horas').clientWidth;
  if (!w) return;
  $('g-horas').innerHTML = svgHoras(w);
  $('g-defectos').innerHTML = svgDefectos(w);
}

export async function actualizar() {
  const nuevas = await pedirHistorial();
  if (!nuevas) return;
  piezas = nuevas;
  pintarPiezas();
}

window.addEventListener('resize', () => { pintarVelocidad(); pintarPiezas(); });
setInterval(() => {
  muestras.push(vel.valor);
  if (muestras.length > MUESTRAS) muestras.shift();
  pintarVelocidad();
}, CADA_MS);

const tip = $('tip');
window.addEventListener('pointermove', e => {
  const t = e.target.closest && e.target.closest('[data-tip]');
  tip.classList.toggle('oculto', !t);
  if (!t) return;
  tip.textContent = t.dataset.tip;
  tip.style.left = `${Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 4)}px`;
  tip.style.top = `${e.clientY + 16}px`;
});

