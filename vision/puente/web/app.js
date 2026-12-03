import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import URDFLoader from './vendor/urdf-loader/URDFLoader.js';
import { construirEscena } from './escena.js';
import { crearPieza, crearPinza, crearManguera, accesoriosRobot, DISCO_ALTO, DISCO_RADIO, PUNTA_A_BASE } from './piezas.js';
import { crearFisica } from './fisica.js';

let depurar = false;
const pendientes = [];
const cuenta = { frames: 0, ejes: 0, sseError: 0 };

function logCliente(txt) {
  if (!depurar) {
    if (pendientes.length < 50) pendientes.push(String(txt));
    return;
  }
  fetch('/api/clientlog', { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: String(txt).slice(0, 3500), keepalive: true }).catch(() => {});
}
window.addEventListener('error', e => logCliente(`error: ${e.message} (${e.filename}:${e.lineno})`));
window.addEventListener('unhandledrejection', e => logCliente(`promesa rechazada: ${e.reason}`));
const consolaError = console.error;
console.error = (...a) => { logCliente('console.error: ' + a.join(' ')); consolaError.apply(console, a); };

function iniciarDepuracion() {
  if (depurar) return;
  depurar = true;
  const gl = renderer.getContext();
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  logCliente(`navegador: ${navigator.userAgent} · ventana ${innerWidth}x${innerHeight}@${devicePixelRatio} · WebGL2=${renderer.capabilities.isWebGL2} · GPU=${ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : 'desconocida'}`);
  pendientes.splice(0).forEach(logCliente);
  setInterval(() => {
    logCliente(`10 s: ${(cuenta.frames / 10).toFixed(0)} fps · ${(cuenta.ejes / 10).toFixed(1)} eventos de ejes/s · errores SSE ${cuenta.sseError} · sinEjes=${estado.sinEjes} · ejes=${estado.ejesActual.map(g => g.toFixed(1))} · robot3D=${robot ? 'cargado' : 'NO cargado'}`);
    cuenta.frames = 0;
    cuenta.ejes = 0;
  }, 10000);
}

const HOME = [0, -90, 90, 0, 90, 0];
const NOMBRES_EJES = ['joint_a1', 'joint_a2', 'joint_a3', 'joint_a4', 'joint_a5', 'joint_a6'];
const MAX_VISTAS = 24;
const MAX_EVENTOS = 200;

const $ = id => document.getElementById(id);
const el = {
  badgeHalcon: $('badge-halcon'),
  badgeRobot: $('badge-robot'),
  hdrFase: $('hdr-fase'),
  hdrCiclo: $('hdr-ciclo'),
  hdrReloj: $('hdr-reloj'),
  avisoConexion: $('aviso-conexion'),
  btnTema: $('btn-tema'),
  veredicto: $('veredicto'),
  visorWrap: $('visor-wrap'),
  cRobot: $('c-robot'),
  avisoEjes: $('aviso-ejes'),
  errUrdf: $('err-urdf'),
  faseTexto: $('fase-texto'),
  listaPasos: $('lista-pasos'),
  kpiPiezas: $('kpi-piezas'),
  kpiBuenas: $('kpi-buenas'),
  kpiMalas: $('kpi-malas'),
  kpiRend: $('kpi-rend'),
  kpiUltimo: $('kpi-ultimo'),
  fotoInfo: $('foto-info'),
  fotoImg: $('foto-img'),
  fotoVacio: $('foto-vacio'),
  metaF00: $('meta-f00'),
  metaF01: $('meta-f01'),
  metaSerie: $('meta-serie'),
  metaMs: $('meta-ms'),
  vistasCount: $('vistas-count'),
  vistasGrid: $('vistas-grid'),
  discoEstado: $('disco-estado'),
  discosWrap: $('discos-wrap'),
  cDisco: $('c-disco'),
  discoVacio: $('disco-vacio'),
  discoHalconBox: $('disco-halcon-box'),
  discoHalconImg: $('disco-halcon-img'),
  eventosCount: $('eventos-count'),
  listaEventos: $('lista-eventos'),
  ejesOut: Array.from({ length: 6 }, (_, i) => $(`eje-${i}`)),
  velOut: Array.from({ length: 6 }, (_, i) => $(`vel-${i}`)),
  velTcp: $('vel-tcp-val')
};

const ctxDisco = el.cDisco.getContext('2d');

const estado = {
  ejesObjetivo: [...HOME],
  ejesActual: [...HOME],
  ejesDesde: [...HOME],
  tMuestra: 0,
  durMuestra: 125,
  sinEjes: true,
  piezaId: null,
  vistas: [],
  vistaSeleccionada: -1,
  disco: null,
  ang0: null,
  discoListo: false,
  colaDisco: Promise.resolve(),
  eventos: [],
  gradosPaso: 15
};

const renderer = new THREE.WebGLRenderer({ canvas: el.cRobot, antialias: true });
renderer.setPixelRatio(devicePixelRatio);
renderer.shadowMap.enabled = true;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x14171c);

const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 50);
camera.position.set(1.4, -4.3, 2.6);
camera.up.set(0, 0, 1);

const controls = new OrbitControls(camera, el.cRobot);
controls.target.set(0.6, 0.1, 0.8);
const camParam = new URLSearchParams(location.search).get('cam');
if (camParam) {
  const v = camParam.split(',').map(Number);
  if (v.length === 6 && v.every(Number.isFinite)) {
    camera.position.set(v[0], v[1], v[2]);
    controls.target.set(v[3], v[4], v[5]);
  }
}

scene.add(new THREE.HemisphereLight(0xffffff, 0x667788, 1.7));
const sol = new THREE.DirectionalLight(0xffffff, 2.2);
sol.position.set(2, -1, 4);
sol.castShadow = true;
sol.shadow.mapSize.set(2048, 2048);
Object.assign(sol.shadow.camera, { left: -3, right: 3, top: 3, bottom: -3, near: 0.5, far: 12 });
scene.add(sol);

const ANCLAS = (construirEscena(THREE, scene) || {}).ANCLAS || {};
const piezaMano = crearPieza(THREE);
piezaMano.position.z = PUNTA_A_BASE - DISCO_ALTO / 2;
piezaMano.visible = false;
const fisica = crearFisica(THREE, scene, {
  crearPieza: () => crearPieza(THREE), radio: DISCO_RADIO, alto: DISCO_ALTO,
  cinta: ANCLAS.cinta, mesa: ANCLAS.mesa, pilas: ANCLAS.pilas
});
fisica.poblarCinta();
const MAX_PILA = 8;
let sembrado = null;
let ultimaClase = 'ok';
const mano = { cuerpo: false, vistoG4: false, libreHasta: 0 };
let piezaEsperada = false;
let soltadaPorPose = false;
const _punta = new THREE.Vector3();
const _qPunta = new THREE.Quaternion();
const _qMano = new THREE.Quaternion();
const _ejeZ = new THREE.Vector3(0, 0, 1);

window.__escena = { fisica, mano, ANCLAS, piezaMano, punta: _punta };

function sincronizarPilas(buenas, malas) {
  const n = [Math.min(buenas, MAX_PILA), Math.min(malas, MAX_PILA)];
  if (sembrado && n[0] >= sembrado[0] && n[1] >= sembrado[1]) return;
  ANCLAS.pilas.forEach((p, i) => { fisica.vaciarPila(p); fisica.sembrarPila(p, n[i]); });
  sembrado = n;
}

function agarrar(cuerpo) {
  if (cuerpo) {
    pinzaRobot.userData.punta.getWorldQuaternion(_qPunta);
    piezaMano.quaternion.copy(_qPunta).invert().multiply(_qMano.setFromAxisAngle(_ejeZ, cuerpo.yaw));
    fisica.quitar(cuerpo);
  } else {
    piezaMano.quaternion.identity();
  }
  piezaMano.visible = true;
  mano.cuerpo = true;
  soltadaPorPose = false;
  mano.vistoG4 = false;
}

function soltar(enPila) {
  piezaMano.updateWorldMatrix(true, false);
  const pos = piezaMano.getWorldPosition(new THREE.Vector3());
  piezaMano.getWorldQuaternion(_qMano);
  const yaw = Math.atan2(2 * (_qMano.w * _qMano.z + _qMano.x * _qMano.y), 1 - 2 * (_qMano.y * _qMano.y + _qMano.z * _qMano.z));
  if (enPila) {
    const p = ANCLAS.pilas[ultimaClase === 'ok' ? 0 : 1];
    pos.set(p.x, p.y, fisica.techoEn(p.x, p.y) + DISCO_ALTO / 2 + 0.02);
  }
  fisica.anadir(pos, yaw);
  soltadaPorPose = !enPila;
  piezaMano.visible = false;
  mano.cuerpo = false;
  mano.libreHasta = performance.now() + 2000;
}

function gestionarMano() {
  if (!pinzaRobot) return;
  pinzaRobot.userData.punta.getWorldPosition(_punta);
  if (piezaEsperada && !soltadaPorPose) {
    if (!mano.cuerpo) agarrar(null);
    mano.vistoG4 = true;
  } else if (mano.cuerpo && mano.vistoG4) {
    return soltar(true);
  }
  if (!mano.cuerpo) {
    if (performance.now() < mano.libreHasta) return;
    const b = fisica.alPie(_punta.x, _punta.y, _punta.z);
    if (b && _punta.z - (b.p.z - DISCO_ALTO / 2) <= PUNTA_A_BASE + 0.004) agarrar(b);
    return;
  }
  for (const p of ANCLAS.pilas) {
    if (Math.hypot(_punta.x - p.x, _punta.y - p.y) < 0.03 && _punta.z <= fisica.techoEn(p.x, p.y) + PUNTA_A_BASE + 0.004) return soltar(false);
  }
}

function actualizarMano(fase, g4) {
  const g = Number(g4);
  const conPieza = (g4 !== null && g4 !== undefined) ? g >= 1 : ['EN_POSICION', 'MOVIENDO', 'APILANDO'].includes(fase);
  piezaEsperada = conPieza;
  if (!conPieza) soltadaPorPose = false;
}

function aplicarTema(tema) {
  const claro = tema === 'claro';
  document.documentElement.dataset.tema = claro ? 'claro' : 'oscuro';
  el.btnTema.textContent = claro ? 'Tema oscuro' : 'Tema claro';
  scene.background.setHex(claro ? 0xdde5ef : 0x14171c);
  localStorage.setItem('tema', claro ? 'claro' : 'oscuro');
}

aplicarTema(localStorage.getItem('tema') === 'claro' ? 'claro' : 'oscuro');
el.btnTema.onclick = () => {
  aplicarTema(document.documentElement.dataset.tema === 'claro' ? 'oscuro' : 'claro');
};

function actualizarReloj() {
  el.hdrReloj.textContent = new Date().toLocaleTimeString('es-ES');
}
actualizarReloj();
setInterval(actualizarReloj, 1000);

const panelRobot = document.getElementById('panel-robot');
const btnAmpliar = document.getElementById('btn-ampliar');
function ampliar(si) {
  panelRobot.classList.toggle('ampliado', si);
  btnAmpliar.textContent = si ? 'Reducir' : 'Ampliar';
}
btnAmpliar.addEventListener('click', () => ampliar(!panelRobot.classList.contains('ampliado')));
document.addEventListener('keydown', e => { if (e.key === 'Escape') ampliar(false); });
if (new URLSearchParams(location.search).has('grande')) ampliar(true);

let robot = null;
new URDFLoader().load('./kr16/kr16_2.urdf', r => {
  robot = r;
  r.traverse(o => {
    if (o.isMesh) {
      o.castShadow = true;
      o.receiveShadow = true;
    }
  });
  Object.values(r.joints).forEach(j => { j.ignoreLimits = true; });
  r.rotation.z = Math.PI / 2;
  r.position.z = 0.043;
  scene.add(r);
  const pinza = crearPinza(THREE);
  if (r.links.tool0) r.links.tool0.add(pinza);
  pinza.userData.punta.add(piezaMano);
  pinzaRobot = pinza;
  estado.ejesActual.forEach((g, i) => aplicar(i, g));
  scene.updateMatrixWorld(true);
  const accesorios = accesoriosRobot(THREE, r);
  scene.updateMatrixWorld(true);
  if (accesorios) manguera = crearManguera(THREE, scene, pinza.userData.anclaTubo, accesorios.userData.anclaTubo, { holgura: 1.3 });
}, undefined, e => {
  logCliente('Error cargando el URDF: ' + e);
  el.errUrdf.textContent = 'Error cargando el URDF: ' + e;
  el.errUrdf.classList.remove('oculto');
});

function aplicar(i, grados) {
  if (robot) robot.setJointValue(NOMBRES_EJES[i], THREE.MathUtils.degToRad(grados));
  el.ejesOut[i].textContent = grados.toFixed(1) + '°';
}

function ajustarVisor() {
  const w = el.visorWrap.clientWidth || 1;
  const h = el.visorWrap.clientHeight || 1;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(ajustarVisor).observe(el.visorWrap);
ajustarVisor();
controls.update();
renderer.render(scene, camera);

let ultimoFrame = performance.now();
let pinzaRobot = null;
let manguera = null;
let apertura = 0;
renderer.setAnimationLoop(ahora => {
  const dtp = Math.min((ahora - ultimoFrame) / 1000, 0.1);
  ultimoFrame = ahora;
  cuenta.frames++;
  if (pinzaRobot) {
    apertura += ((piezaMano.visible ? 1 : 0) - apertura) * (1 - Math.exp(-dtp * 5));
    pinzaRobot.userData.abrir(apertura);
  }
  const f = Math.min(1, (ahora - estado.tMuestra) / estado.durMuestra);
  for (let i = 0; i < 6; i++) {
    estado.ejesActual[i] = estado.ejesDesde[i] + (estado.ejesObjetivo[i] - estado.ejesDesde[i]) * f;
    aplicar(i, estado.ejesActual[i]);
  }
  scene.updateMatrixWorld(true);
  fisica.paso(dtp);
  gestionarMano();
  if (manguera) manguera.actualizar(dtp);
  controls.update();
  renderer.render(scene, camera);
});

function marcarBadge(nodo, ok) {
  nodo.classList.remove('ok', 'mal');
  if (ok === true) nodo.classList.add('ok');
  else if (ok === false) nodo.classList.add('mal');
}

function actualizarEnlace(enlace) {
  if (!enlace) {
    marcarBadge(el.badgeHalcon, null);
    marcarBadge(el.badgeRobot, null);
    return;
  }
  marcarBadge(el.badgeHalcon, Boolean(enlace.halcon));
  marcarBadge(el.badgeRobot, Boolean(enlace.robot));
}

function mostrarVelocidades(ev) {
  const v = ev && Array.isArray(ev.v) && ev.v.length === 6 ? ev.v : null;
  const vp = ev && Array.isArray(ev.vp) && ev.vp.length === 6 ? ev.vp : null;
  for (let i = 0; i < 6; i++) {
    el.velOut[i].textContent = vp ? `${Number(vp[i]).toFixed(0)} %` : v ? `${Math.abs(v[i]).toFixed(0)} °/s` : '— °/s';
  }
  const tcp = ev && typeof ev.tcp === 'number' ? ev.tcp : null;
  const ov = ev && typeof ev.ov === 'number' ? ` · override ${ev.ov} %` : '';
  el.velTcp.textContent = tcp === null ? (v ? `${Math.max(...v.map(Math.abs)).toFixed(0)} °/s (eje más rápido)${ov}` : '—') : `${tcp.toFixed(2)} m/s${ov}`;
}

let ultimaMuestra = 0;
function actualizarEjes(a, ev) {
  if (Array.isArray(a) && a.length === 6) {
    const ahora = performance.now();
    const nuevos = a.map(Number);
    const primera = estado.sinEjes;
    estado.sinEjes = false;
    estado.ejesDesde = primera ? [...nuevos] : [...estado.ejesActual];
    estado.ejesObjetivo = nuevos;
    estado.durMuestra = primera || !ultimaMuestra ? 1 : Math.min(400, Math.max(40, ahora - ultimaMuestra));
    estado.tMuestra = ahora;
    ultimaMuestra = ahora;
    el.avisoEjes.classList.add('oculto');
    mostrarVelocidades(ev);
  } else {
    estado.sinEjes = true;
    ultimaMuestra = 0;
    estado.ejesDesde = [...estado.ejesActual];
    estado.ejesObjetivo = [...HOME];
    estado.tMuestra = performance.now();
    estado.durMuestra = 600;
    el.avisoEjes.classList.remove('oculto');
    mostrarVelocidades(null);
  }
}

function actualizarFase(ev) {
  const fase = ev.fase || '—';
  el.hdrFase.textContent = fase;
  if (ev.ciclo !== undefined && ev.ciclo !== null) el.hdrCiclo.textContent = ev.ciclo;

  const g4 = ev.estado_g4;
  el.listaPasos.querySelectorAll('li').forEach(li => {
    li.classList.toggle('activo', g4 !== null && g4 !== undefined && Number(li.dataset.g4) === Number(g4));
  });
  el.faseTexto.textContent = g4 !== null && g4 !== undefined ? `G4: ${g4}` : fase;
  actualizarMano(ev.fase, g4);
}

function actualizarKpi(kpi) {
  if (!kpi) return;
  const piezas = Number(kpi.piezas || 0);
  const buenas = Number(kpi.buenas || 0);
  const malas = Number(kpi.malas || 0);
  const ultimo = Number(kpi.ultimo_ms || 0);
  el.kpiPiezas.textContent = piezas;
  el.kpiBuenas.textContent = buenas;
  el.kpiMalas.textContent = malas;
  el.kpiRend.textContent = piezas > 0 ? ((buenas / piezas) * 100).toFixed(1) + '%' : '—';
  el.kpiUltimo.textContent = ultimo > 0 ? (ultimo / 1000).toFixed(2) + ' s' : '—';
  sincronizarPilas(buenas, malas);
}

function mostrarVeredicto(ev) {
  ultimaClase = (ev.clase !== null && ev.clase !== '' && Number(ev.clase) === 0) ? 'ok' : 'nok';
  el.veredicto.classList.remove('oculto', 'ok', 'nok');
  if (ev.clase !== null && ev.clase !== '' && Number(ev.clase) === 0) {
    el.veredicto.classList.add('ok');
    el.veredicto.textContent = 'PIEZA OK';
  } else {
    el.veredicto.classList.add('nok');
    const faltanTxt = Array.isArray(ev.faltan)
      ? ev.faltan.join(', ')
      : (ev.faltan ? String(ev.faltan) : '');
    el.veredicto.textContent = `PIEZA NOK · ${ev.clase_txt || ev.clase}${faltanTxt ? ` (faltan: ${faltanTxt})` : ''}`;
  }
}

function mostrarFin(ev) {
  mostrarVeredicto(ev);
  if (ev.disco_url) {
    el.discoHalconImg.src = ev.disco_url;
    el.discoHalconBox.classList.remove('oculto');
    el.discosWrap.classList.add('doble');
  }
}

function ocultarVeredicto() {
  el.veredicto.classList.add('oculto');
  el.veredicto.textContent = '';
}

function mostrarFoto(idx) {
  const v = estado.vistas[idx];
  if (!v) return;
  estado.vistaSeleccionada = idx;
  el.fotoInfo.textContent = `paso ${v.paso} · ${Number(v.angulo).toFixed(0)}°`;
  el.metaF00.textContent = v.f00 !== undefined ? Number(v.f00).toFixed(2) : '—';
  el.metaF01.textContent = v.f01 !== undefined ? Number(v.f01).toFixed(2) : '—';
  el.metaSerie.textContent = v.serie ? `${v.serie} (${v.coinc ?? 0}/9)` : `— (${v.coinc ?? 0}/9)`;
  el.metaMs.textContent = v.ms !== undefined ? `${v.ms} ms` : '—';

  if (v.url) {
    el.fotoImg.src = v.url;
    el.fotoImg.classList.remove('oculto');
    el.fotoVacio.classList.add('oculto');
  } else {
    el.fotoImg.removeAttribute('src');
    el.fotoImg.classList.add('oculto');
    el.fotoVacio.textContent = 'Sin fichero de imagen';
    el.fotoVacio.classList.remove('oculto');
  }
  actualizarMarcadoVistas();
}

function actualizarMarcadoVistas() {
  const items = el.vistasGrid.children;
  const ult = estado.vistas.length - 1;
  for (let i = 0; i < items.length; i++) {
    items[i].classList.toggle('ultima', i === ult);
    items[i].classList.toggle('seleccionada', i === estado.vistaSeleccionada && i !== ult);
  }
}

function refrescarEstadoDisco() {
  if (!estado.disco) {
    el.discoEstado.textContent = 'sin calibración del eje';
    el.discoVacio.classList.remove('oculto');
    el.cDisco.classList.add('oculto');
  } else {
    el.discoEstado.textContent = `eje (${estado.disco.eje_col}, ${estado.disco.eje_fila})`;
    el.discoVacio.classList.add('oculto');
    el.cDisco.classList.remove('oculto');
  }
}

function limpiarPieza() {
  estado.piezaId = null;
  estado.vistas = [];
  estado.vistaSeleccionada = -1;
  estado.ang0 = null;
  estado.discoListo = false;
  estado.colaDisco = Promise.resolve();

  el.fotoInfo.textContent = 'sin captura';
  el.fotoImg.removeAttribute('src');
  el.fotoImg.classList.add('oculto');
  el.fotoVacio.textContent = 'Esperando imagen…';
  el.fotoVacio.classList.remove('oculto');
  el.metaF00.textContent = '—';
  el.metaF01.textContent = '—';
  el.metaSerie.textContent = '—';
  el.metaMs.textContent = '—';

  el.vistasGrid.innerHTML = '';
  el.vistasCount.textContent = `0 / ${MAX_VISTAS}`;

  ctxDisco.clearRect(0, 0, el.cDisco.width, el.cDisco.height);
  el.discoHalconBox.classList.add('oculto');
  el.discoHalconImg.removeAttribute('src');
  el.discosWrap.classList.remove('doble');
  refrescarEstadoDisco();
}

function cargarImagen(url) {
  return new Promise(resolve => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = url;
  });
}

function dibujarEnDisco(img, vista, disco, ang0) {
  const ancho = vista.ancho || img.naturalWidth;
  const alto = vista.alto || img.naturalHeight;
  const f = img.naturalWidth / ancho;
  const rOrig = Math.max(
    Math.hypot(0 - disco.eje_col, 0 - disco.eje_fila),
    Math.hypot(ancho - disco.eje_col, 0 - disco.eje_fila),
    Math.hypot(0 - disco.eje_col, alto - disco.eje_fila),
    Math.hypot(ancho - disco.eje_col, alto - disco.eje_fila)
  );
  const R = f * rOrig;
  const lado = Math.ceil(2 * R);
  if (!estado.discoListo || el.cDisco.width !== lado || el.cDisco.height !== lado) {
    el.cDisco.width = lado;
    el.cDisco.height = lado;
    ctxDisco.clearRect(0, 0, lado, lado);
    estado.discoListo = true;
  }
  ctxDisco.save();
  ctxDisco.translate(R, R);
  ctxDisco.rotate(disco.sentido * ((vista.angulo - ang0) * Math.PI / 180));
  ctxDisco.translate(-disco.eje_col * f, -disco.eje_fila * f);
  ctxDisco.drawImage(img, 0, 0);
  ctxDisco.restore();
}

function encolarDisco(vista) {
  if (!estado.disco || !vista.url) return;
  if (estado.ang0 === null) estado.ang0 = Number(vista.angulo || 0);
  const piezaId = estado.piezaId;
  const ang0 = estado.ang0;
  const disco = estado.disco;
  const carga = cargarImagen(vista.url);
  estado.colaDisco = estado.colaDisco.then(async () => {
    const img = await carga;
    if (!img || estado.piezaId !== piezaId || !estado.disco) return;
    dibujarEnDisco(img, vista, disco, ang0);
  });
}

function agregarVista(vista) {
  if (estado.vistas.length >= MAX_VISTAS) return;
  const idx = estado.vistas.length;
  estado.vistas.push(vista);

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'vista-item';
  btn.title = `Paso ${vista.paso} · ${Number(vista.angulo).toFixed(1)}°`;
  btn.onclick = () => mostrarFoto(idx);

  if (vista.url) {
    const im = document.createElement('img');
    im.src = vista.url;
    im.alt = `Vista ${vista.paso}`;
    btn.appendChild(im);
  }
  const ang = document.createElement('span');
  ang.className = 'ang';
  ang.textContent = `${Number(vista.angulo).toFixed(0)}°`;
  btn.appendChild(ang);

  el.vistasGrid.appendChild(btn);
  el.vistasCount.textContent = `${estado.vistas.length} / ${MAX_VISTAS}`;

  mostrarFoto(idx);
  encolarDisco(vista);
}

function horaCorta(ts) {
  if (!ts) return new Date().toLocaleTimeString('es-ES');
  const t = String(ts);
  const pos = t.indexOf('T');
  return pos >= 0 ? t.slice(pos + 1, pos + 9) : t.slice(0, 8);
}

function renderEventos() {
  el.listaEventos.innerHTML = '';
  for (let i = estado.eventos.length - 1; i >= 0; i--) {
    const item = estado.eventos[i];
    const li = document.createElement('li');
    li.className = item.nivel || 'INFO';
    const ts = document.createElement('span');
    ts.className = 'ts';
    ts.textContent = horaCorta(item.ts);
    li.appendChild(ts);
    li.appendChild(document.createTextNode(item.texto));
    el.listaEventos.appendChild(li);
  }
  el.eventosCount.textContent = estado.eventos.length;
}

function agregarEvento(item) {
  estado.eventos.push(item);
  if (estado.eventos.length > MAX_EVENTOS) {
    estado.eventos.splice(0, estado.eventos.length - MAX_EVENTOS);
  }
  renderEventos();
}

function lineaPiezaFin(ev) {
  const ok = ev.clase !== null && ev.clase !== '' && Number(ev.clase) === 0;
  const faltanTxt = Array.isArray(ev.faltan)
    ? ev.faltan.join(', ')
    : (ev.faltan ? String(ev.faltan) : '');
  const seg = ev.ms ? ` · ${(Number(ev.ms) / 1000).toFixed(2)} s` : '';
  return {
    nivel: ok ? 'OK' : 'ERROR',
    ts: ev.ts,
    texto: `Pieza ${ev.pieza || '?'}: ${ok ? 'OK' : (ev.clase_txt || ev.clase)}${faltanTxt ? ` (faltan: ${faltanTxt})` : ''}${seg}`
  };
}

function manejarEvento(ev) {
  if (!ev || !ev.t) return;
  el.avisoConexion.classList.add('oculto');

  switch (ev.t) {
    case 'snapshot': {
      if (ev.depurar) iniciarDepuracion();
      estado.disco = ev.disco || null;
      estado.gradosPaso = ev.grados_paso || 15;
      actualizarEnlace(ev.enlace);
      actualizarFase(ev);
      actualizarEjes(ev.ejes, ev.vel);
      actualizarKpi(ev.kpi);
      limpiarPieza();
      ocultarVeredicto();

      const listaEv = Array.isArray(ev.eventos) ? ev.eventos.slice(-MAX_EVENTOS) : [];
      estado.eventos = listaEv.map(x => ({
        nivel: x.nivel || 'INFO',
        ts: x.ts,
        texto: x.texto || ''
      }));
      if (estado.eventos.length === 0 && Array.isArray(ev.ultimas)) {
        ev.ultimas.forEach(u => estado.eventos.push(lineaPiezaFin(u)));
      }
      renderEventos();

      if (ev.pieza && ev.pieza.pieza) {
        estado.piezaId = ev.pieza.pieza;
        const vistas = Array.isArray(ev.pieza.vistas) ? ev.pieza.vistas : [];
        vistas.forEach(v => agregarVista(v));
        if (ev.pieza.fin) mostrarFin(ev.pieza.fin);
      } else if (Array.isArray(ev.ultimas) && ev.ultimas.length > 0) {
        mostrarVeredicto(ev.ultimas[ev.ultimas.length - 1]);
      }
      break;
    }
    case 'enlace':
      actualizarEnlace(ev);
      break;
    case 'ejes':
      cuenta.ejes++;
      actualizarEjes(ev.a, ev);
      break;
    case 'fase':
      actualizarFase(ev);
      break;
    case 'pieza_ini':
      ocultarVeredicto();
      limpiarPieza();
      estado.piezaId = ev.pieza;
      break;
    case 'imagen':
      if (!estado.piezaId || estado.piezaId !== ev.pieza) {
        limpiarPieza();
        estado.piezaId = ev.pieza;
      }
      agregarVista(ev);
      break;
    case 'pieza_fin':
      mostrarFin(ev);
      if (ev.kpi) actualizarKpi(ev.kpi);
      agregarEvento(lineaPiezaFin(ev));
      break;
    case 'evento':
      agregarEvento({
        nivel: ev.nivel || 'INFO',
        ts: ev.ts,
        texto: ev.origen ? `[${ev.origen}] ${ev.texto}` : (ev.texto || '')
      });
      break;
  }
}

function generarVistaMock(paso, ciclo) {
  const c = document.createElement('canvas');
  c.width = 480;
  c.height = 384;
  const ctx = c.getContext('2d');

  const h1 = (paso * 15 + ciclo * 40) % 360;
  const h2 = (h1 + 55) % 360;
  const grad = ctx.createLinearGradient(0, 0, 480, 384);
  grad.addColorStop(0, `hsl(${h1}, 65%, 36%)`);
  grad.addColorStop(1, `hsl(${h2}, 70%, 20%)`);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 480, 384);

  ctx.strokeStyle = 'rgba(255,255,255,0.45)';
  ctx.lineWidth = 4;
  ctx.strokeRect(14, 14, 452, 356);

  ctx.fillStyle = '#ffffff';
  ctx.font = 'bold 72px system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(`#${paso}`, 240, 175);

  ctx.font = '600 26px system-ui, sans-serif';
  ctx.fillStyle = '#dbeafe';
  ctx.fillText(`${paso * 15}°`, 240, 245);

  return c.toDataURL('image/png');
}

function iniciarMock(rapido) {
  const pasoMs = rapido ? 50 : 600;
  let ciclo = 1;
  let paso = 0;
  let piezas = 0;
  let buenas = 0;
  let malas = 0;
  let piezaId = '20261203-140000-001';
  let faseMock = 'REC';

  manejarEvento({
    t: 'snapshot',
    enlace: { halcon: true, robot: true },
    fase: 'LIBRE',
    ciclo: 0,
    angulo: 0,
    ejes: [...HOME],
    pieza: null,
    ultimas: [],
    kpi: { piezas: 0, buenas: 0, malas: 0, ultimo_ms: 0 },
    eventos: [{ nivel: 'INFO', origen: 'mock', texto: 'Modo simulación activo', ts: new Date().toISOString() }],
    disco: { eje_fila: 648, eje_col: -376, sentido: -1 },
    grados_paso: 15
  });

  function empezarPieza() {
    paso = 0;
    piezaId = `20261203-1400${String(ciclo).padStart(2, '0')}-${String(ciclo).padStart(3, '0')}`;
    faseMock = 'CAM';
    manejarEvento({ t: 'fase', fase: 'EN_POSICION', ciclo, angulo: 0, estado_g4: 0 });
    manejarEvento({ t: 'ejes', a: [108, -72, 82, 0, 80, 0] });
    setTimeout(() => {
      manejarEvento({ t: 'fase', fase: 'EN_POSICION', ciclo, angulo: 0, estado_g4: 1 });
      manejarEvento({ t: 'pieza_ini', pieza: piezaId, ciclo, ts: new Date().toISOString() });
      manejarEvento({ t: 'evento', nivel: 'INFO', origen: 'halcon', texto: `Inicio inspección ${piezaId}`, ts: new Date().toISOString() });
      avanzarPaso();
    }, pasoMs);
  }

  function avanzarPaso() {
    if (paso < 24) {
      const angulo = paso * 15;
      const esOk = ciclo % 2 === 1;
      const f00 = paso === 4 ? 0.96 : 0.05;
      const f01 = esOk && paso === 14 ? 0.94 : 0.04;
      const coinc = paso >= 8 ? Math.min(9, paso - 5) : 0;
      manejarEvento({ t: 'ejes', a: [108, -72, 82, 0, 80, angulo] });
      manejarEvento({
        t: 'imagen',
        pieza: piezaId,
        paso,
        angulo,
        f00,
        f01,
        serie: coinc >= 7 ? 'A40928173' : '',
        coinc,
        conf: coinc >= 7 ? 0.91 : 0.12,
        ms: 420 + (paso % 5) * 35,
        ancho: 1280,
        alto: 1024,
        url: generarVistaMock(paso, ciclo)
      });
      paso++;
      if (paso < 24) {
        manejarEvento({ t: 'fase', fase: 'MOVIENDO', ciclo, angulo, estado_g4: 2 });
      }
      setTimeout(avanzarPaso, pasoMs);
    } else {
      const esOk = ciclo % 2 === 1;
      piezas++;
      if (esOk) buenas++;
      else malas++;
      const ultimoMs = 24 * pasoMs;
      manejarEvento({
        t: 'fase',
        fase: 'APILANDO',
        ciclo,
        angulo: 345,
        estado_g4: esOk ? 3 : 4
      });
      manejarEvento({
        t: 'ejes',
        a: esOk ? [-35, -60, 75, 0, 75, 345] : [45, -60, 75, 0, 75, 345]
      });
      manejarEvento({
        t: 'pieza_fin',
        pieza: piezaId,
        ciclo,
        clase: esOk ? 0 : 2,
        clase_txt: esOk ? 'OK' : 'FALTA_01',
        faltan: esOk ? '' : '01',
        serie: 'A40928173',
        conf: 0.91,
        vistas: 24,
        giro_total: 345,
        ms: ultimoMs,
        disco_url: '',
        ts: new Date().toISOString(),
        kpi: { piezas, buenas, malas, ultimo_ms: ultimoMs }
      });
      ciclo++;
      setTimeout(empezarPieza, pasoMs * 3);
    }
  }

  setInterval(() => {
    if (faseMock === 'CAM') {
      const t = performance.now() / 1000;
      const a6 = Math.min(345, paso * 15);
      manejarEvento({
        t: 'ejes',
        a: [18 + Math.sin(t) * 0.4, -72 + Math.cos(t) * 0.3, 82, 0, 80, a6]
      });
    }
  }, rapido ? 60 : 250);

  empezarPieza();
}

const params = new URLSearchParams(location.search);
if (params.get('mock') === '1') {
  iniciarMock(params.get('rapido') === '1');
} else {
  const es = new EventSource('/events');
  es.onmessage = e => {
    try {
      manejarEvento(JSON.parse(e.data));
    } catch {
      // ignorar línea malformada
    }
  };
  es.onerror = () => {
    cuenta.sseError++;
    logCliente('SSE: error de conexión (el navegador reintenta)');
    el.avisoConexion.classList.remove('oculto');
    marcarBadge(el.badgeHalcon, null);
    marcarBadge(el.badgeRobot, null);
  };
}
