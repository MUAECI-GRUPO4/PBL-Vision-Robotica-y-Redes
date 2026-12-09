import { recargar, abrirFicha } from './historial.js';
import { actualizar as actualizarGraficos } from './graficos.js';

const pantallas = ['resumen', 'inspeccion', 'robot', 'historial', 'pieza', 'eventos'];

function ir() {
  const hash = location.hash.slice(1) || 'resumen';
  const corte = hash.indexOf('/');
  const ruta = corte < 0 ? hash : hash.slice(0, corte);
  let arg = corte < 0 ? '' : hash.slice(corte + 1);
  try { arg = decodeURIComponent(arg); } catch { arg = ''; }
  const pantalla = pantallas.includes(ruta) ? ruta : 'resumen';
  pantallas.forEach(p => document.getElementById(`p-${p}`).classList.toggle('oculto', p !== pantalla));
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('activa', a.dataset.ruta === (pantalla === 'pieza' ? 'historial' : pantalla)));
  if (pantalla === 'historial') recargar();
  else if (pantalla === 'resumen') actualizarGraficos();
  else if (pantalla === 'pieza') abrirFicha(arg);
  window.dispatchEvent(new Event('resize'));
}

window.addEventListener('hashchange', ir);
ir();
