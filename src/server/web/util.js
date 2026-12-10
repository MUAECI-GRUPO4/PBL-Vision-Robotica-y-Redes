export const $ = id => document.getElementById(id);
export const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const esOk = p => p.clase !== null && p.clase !== '' && Number(p.clase) === 0;
export const hora = ts => (ts ? String(ts).replace('T', ' ').slice(0, 19) : '—');
export const num = (n, dec) => Number(n).toFixed(dec).replace('.', ',');
export const segundos = ms => (ms ? `${num(ms / 1000, 1)} s` : '—');
// FALTA_01 -> "Falta 01"
export const resultado = p => {
  const t = String(p.clase_txt || '').replace(/_/g, ' ').toLowerCase();
  return esOk(p) ? 'OK' : t ? t[0].toUpperCase() + t.slice(1) : 'Sin clase';
};
export const diaDe = d => d.toLocaleDateString('sv');
// r: '' todas, 'NOK' todas las malas, o un resultado concreto ("OK", "Falta 01"...). dia: AAAA-MM-DD.
export const pasaFiltro = (p, { q = '', r = '', dia = '' }) =>
  (!r || (r === 'NOK' ? !esOk(p) : resultado(p) === r)) &&
  (!dia || String(p.ts).startsWith(dia)) &&
  `${hora(p.ts)} ${p.pieza} ${p.serie} ${resultado(p)}`.toLowerCase().includes(q.trim().toLowerCase());
export const enlaceHistorial = filtro => `#historial/${new URLSearchParams(filtro)}`;
// Igual que vision.score_sello_min de vision.json: desde aquí HALCON da el sello por encontrado.
const SELLO_MIN = 0.7;
export const sellos = v => ['00', '01'].filter(s => Number(v[`f${s}`]) >= SELLO_MIN);
export const pedirHistorial = async () => {
  try { return await (await fetch('/api/historial', { cache: 'no-store' })).json(); } catch { return null; }
};
