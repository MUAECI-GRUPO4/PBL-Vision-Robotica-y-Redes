export const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const esOk = p => p.clase !== null && p.clase !== '' && Number(p.clase) === 0;
export const hora = ts => (ts ? String(ts).replace('T', ' ').slice(0, 19) : '—');
export const pedirHistorial = async () => {
  try { return await (await fetch('/api/historial', { cache: 'no-store' })).json(); } catch { return null; }
};
