import { recargar, abrirFicha, filtrarPor } from './historial.js';

const pantallas = ['vivo', 'robot', 'datos', 'historial', 'pieza'];

function ir() {
  const hash = location.hash.slice(1);
  const corte = hash.indexOf('/');
  const ruta = corte < 0 ? hash : hash.slice(0, corte);
  const arg = corte < 0 ? '' : hash.slice(corte + 1);
  const pantalla = pantallas.includes(ruta) ? ruta : 'vivo';
  pantallas.forEach(p => document.getElementById(`p-${p}`).classList.toggle('oculto', p !== pantalla));
  document.querySelectorAll('#nav a').forEach(a => {
    const activa = a.dataset.ruta === (pantalla === 'pieza' ? 'historial' : pantalla);
    a.classList.toggle('activa', activa);
    if (activa) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  if (pantalla === 'historial') {
    if (arg) filtrarPor(new URLSearchParams(arg));
    recargar();
  } else if (pantalla === 'pieza') {
    try { abrirFicha(decodeURIComponent(arg)); } catch { abrirFicha(''); }
  }
  window.dispatchEvent(new Event('resize'));
}

window.addEventListener('hashchange', ir);
ir();
