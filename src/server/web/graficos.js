import { esc, esOk, pedirHistorial } from './util.js';

const W = 460, H = 200, M = { l: 30, r: 10, t: 14, b: 28 };
const vacio = '<div class="vacio">sin datos</div>';

function porHora(piezas) {
  const ahora = new Date();
  ahora.setMinutes(0, 0, 0);
  const cubos = Array.from({ length: 8 }, (_, i) => ({ t: ahora.getTime() - (7 - i) * 3600000, ok: 0, n: 0 }));
  for (const p of piezas) {
    const c = cubos.find(c => { const d = new Date(p.ts).getTime(); return d >= c.t && d < c.t + 3600000; });
    if (c) { c.n++; if (esOk(p)) c.ok++; }
  }
  return cubos;
}

function svgHoras(cubos) {
  if (!cubos.some(c => c.n)) return vacio;
  const bw = (W - M.l - M.r) / cubos.length;
  const alto = H - M.t - M.b;
  const barras = cubos.map((c, i) => {
    const x = M.l + i * bw + 4;
    const h = c.n ? alto * c.ok / c.n : 0;
    const etiqueta = new Date(c.t).getHours().toString().padStart(2, '0') + 'h';
    return `<rect class="barra" x="${x}" y="${M.t + alto - h}" width="${bw - 8}" height="${h}"/>` +
      (c.n && c.ok < c.n ? `<rect class="barra mala" x="${x}" y="${M.t}" width="${bw - 8}" height="${alto - h}"/>` : '') +
      `<text x="${x + (bw - 8) / 2}" y="${H - 10}" text-anchor="middle">${etiqueta}</text>` +
      `<text x="${x + (bw - 8) / 2}" y="${M.t - 3}" text-anchor="middle">${c.n ? c.ok + '/' + c.n : ''}</text>`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Rendimiento por hora">` +
    `<text x="0" y="${M.t + 8}">100</text><text x="6" y="${H - M.b}">0</text>${barras}</svg>`;
}

function svgPareto(piezas) {
  const cuenta = {};
  for (const p of piezas) if (!esOk(p)) cuenta[p.clase_txt || String(p.clase)] = (cuenta[p.clase_txt || String(p.clase)] || 0) + 1;
  const filas = Object.entries(cuenta).sort((a, b) => b[1] - a[1]);
  if (!filas.length) return vacio;
  const total = filas.reduce((s, f) => s + f[1], 0);
  const bw = Math.min(110, (W - M.l - M.r) / filas.length);
  const alto = H - M.t - M.b;
  let acum = 0;
  const puntos = [];
  const barras = filas.map(([nombre, n], i) => {
    const x = M.l + i * bw + 6;
    const h = alto * n / filas[0][1];
    acum += n;
    puntos.push(`${x + (bw - 12) / 2},${M.t + alto - alto * acum / total}`);
    return `<rect class="barra mala" x="${x}" y="${M.t + alto - h}" width="${bw - 12}" height="${h}"/>` +
      `<text x="${x + (bw - 12) / 2}" y="${M.t + alto - h - 3}" text-anchor="middle">${n}</text>` +
      `<text x="${x + (bw - 12) / 2}" y="${H - 10}" text-anchor="middle">${esc(nombre)}</text>`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Pareto de defectos">${barras}<polyline class="linea" points="${puntos.join(' ')}"/></svg>`;
}

export async function actualizar() {
  const piezas = await pedirHistorial();
  if (!piezas) return;
  document.getElementById('g-horas').innerHTML = svgHoras(porHora(piezas));
  document.getElementById('g-pareto').innerHTML = svgPareto(piezas);
}
