import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import URDFLoader from './vendor/urdf-loader/URDFLoader.js';
import { construirEscena } from './escena.js';
import { crearPieza, crearPinza, crearManguera, accesoriosRobot, DISCO_ALTO, DISCO_RADIO, PUNTA_A_BASE } from './piezas.js';
import { crearFisica } from './fisica.js';
import { alTerminarPieza, nuevoEvento, ponerEventos } from './historial.js';
import { actualizar as actualizarGraficos, paso, velocidad } from './graficos.js';
import { nuevaPieza, nuevaVista, terminarPieza } from './vivo.js';
import { $, esOk } from './util.js';
import './nav.js';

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
const el = {
  visorWrap: $('visor-wrap'),
  cRobot: $('c-robot'),
  avisoEjes: $('aviso-ejes'),
  errUrdf: $('err-urdf'),
  aviso: $('aviso')
};

const estado = {
  ejesObjetivo: [...HOME],
  ejesActual: [...HOME],
  ejesDesde: [...HOME],
  tMuestra: 0,
  durMuestra: 125,
  sinEjes: true
};

const renderer = new THREE.WebGLRenderer({ canvas: el.cRobot, antialias: true });
renderer.setPixelRatio(devicePixelRatio);
renderer.shadowMap.enabled = true;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0xd4d4d4);

const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 50);
camera.up.set(0, 0, 1);

const controls = new OrbitControls(camera, el.cRobot);
const CAMARAS = {
  general: [2.1, -2.0, 2.6, 0.45, 0.3, 0.8],
  cinta: [2.1, -0.3, 2.2, 0.6, 0.7, 0.8],
  camara: [0.5, -0.9, 1.6, 1.15, 0.45, 1.2],
  pilas: [0.4, -1.7, 1.5, -0.75, -0.35, 0.5]
};
function encuadrar([x, y, z, ax, ay, az]) {
  camera.position.set(x, y, z);
  controls.target.set(ax, ay, az);
}
encuadrar(CAMARAS.general);
$('camaras').onclick = e => {
  const b = e.target.closest('button');
  if (!b) return;
  ponerPov(b.dataset.c === 'pov');
  if (!pov) encuadrar(CAMARAS[b.dataset.c]);
};

// POV: cámara encima de la muñeca, mirando hacia la pinza y con el horizonte nivelado.
const POV = { atras: 0.02, arriba: 0.24, mira: 0.4 };
const _eje = new THREE.Vector3();
const _mira = new THREE.Vector3();
const _arriba = new THREE.Vector3();
let pov = false;
function ponerPov(activo) {
  pov = activo;
  controls.enabled = !activo;
  camera.up.set(0, 0, 1);
  camera.fov = activo ? 65 : 40;
  camera.updateProjectionMatrix();
  $('camaras').querySelector('[data-c=pov]').classList.toggle('activo', activo);
}
function seguirMuneca() {
  const m = robot.links.link_5.matrixWorld;
  camera.position.setFromMatrixPosition(m);
  _eje.set(1, 0, 0).transformDirection(m);
  // Pinza en horizontal: arriba es el techo. Pinza hacia el suelo: gira con A1 de la cinta a la mesa, recta con cada una.
  let az = Math.atan2(camera.position.y, camera.position.x);
  if (az < -Math.PI / 2) az += 2 * Math.PI;
  const mesa = ANCLAS.mesa.ang + Math.PI / 2;
  const rumbo = mesa * THREE.MathUtils.clamp((az - 0.35) / (mesa - 0.35), 0, 1);
  const haciaSuelo = THREE.MathUtils.smoothstep(Math.abs(_eje.z), 0.3, 0.9);
  _arriba.set(0, 0, 1).addScaledVector(_eje, -_eje.z).normalize().multiplyScalar(1 - haciaSuelo);
  _arriba.x += Math.cos(rumbo) * haciaSuelo;
  _arriba.y += Math.sin(rumbo) * haciaSuelo;
  _arriba.addScaledVector(_eje, -_arriba.dot(_eje)).normalize();
  _mira.copy(camera.position).addScaledVector(_eje, POV.mira);
  camera.position.addScaledVector(_eje, -POV.atras).addScaledVector(_arriba, POV.arriba);
  camera.up.copy(_arriba);
  camera.lookAt(_mira);
}
const camParam = new URLSearchParams(location.search).get('cam');
if (camParam) {
  const v = camParam.split(',').map(Number);
  if (v.length === 6 && v.every(Number.isFinite)) encuadrar(v);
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
  if (el.visorWrap.offsetParent === null) return;
  if (pov && robot) seguirMuneca(); else controls.update();
  renderer.render(scene, camera);
});

const fallos = { web: false, halcon: false, robot: false, evento: '' };
let tEvento = 0;

function pintarAviso() {
  const textos = fallos.web ? ['Sin conexión con el servidor'] :
    [fallos.halcon && 'HALCON desconectado', fallos.robot && 'Robot desconectado', fallos.evento].filter(Boolean);
  el.aviso.textContent = [...new Set(textos)].join(' · ');
  el.aviso.classList.toggle('oculto', !textos.length);
}

function actualizarEnlace(enlace) {
  fallos.halcon = !enlace || !enlace.halcon;
  fallos.robot = !enlace || !enlace.robot;
  if (fallos.robot) {
    velocidad(null);
    paso(null);
  }
  pintarAviso();
}

function avisarEvento(ev) {
  if (ev.nivel !== 'WARN' && ev.nivel !== 'ERROR') return;
  fallos.evento = ev.texto || '';
  pintarAviso();
  clearTimeout(tEvento);
  tEvento = setTimeout(() => { fallos.evento = ''; pintarAviso(); }, 10000);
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
    velocidad(ev);
  } else {
    estado.sinEjes = true;
    ultimaMuestra = 0;
    estado.ejesDesde = [...estado.ejesActual];
    estado.ejesObjetivo = [...HOME];
    estado.tMuestra = performance.now();
    estado.durMuestra = 600;
    el.avisoEjes.classList.remove('oculto');
    velocidad(null);
  }
}

function actualizarFase(ev) {
  paso(ev.fase);
  actualizarMano(ev.fase, ev.estado_g4);
}

function actualizarKpi(kpi) {
  if (kpi) sincronizarPilas(Number(kpi.buenas || 0), Number(kpi.malas || 0));
}

function mostrarFin(ev) {
  ultimaClase = esOk(ev) ? 'ok' : 'nok';
  terminarPieza(ev);
}

function manejarEvento(ev) {
  if (!ev || !ev.t) return;
  fallos.web = false;
  pintarAviso();

  switch (ev.t) {
    case 'snapshot':
      if (ev.depurar) iniciarDepuracion();
      actualizarFase(ev);
      actualizarEjes(ev.ejes, ev.vel);
      actualizarEnlace(ev.enlace);
      actualizarKpi(ev.kpi);
      ponerEventos(ev.eventos || []);
      nuevaPieza(null);
      if (ev.pieza && ev.pieza.pieza) {
        nuevaPieza(ev.pieza.pieza);
        (ev.pieza.vistas || []).forEach(nuevaVista);
        if (ev.pieza.fin) mostrarFin(ev.pieza.fin);
      }
      actualizarGraficos();
      break;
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
      nuevaPieza(ev.pieza);
      break;
    case 'imagen':
      nuevaVista(ev);
      break;
    case 'pieza_fin':
      mostrarFin(ev);
      actualizarKpi(ev.kpi);
      alTerminarPieza();
      actualizarGraficos();
      break;
    case 'evento':
      nuevoEvento(ev);
      avisarEvento(ev);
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
    fallos.web = true;
    pintarAviso();
    velocidad(null);
    paso(null);
  };
}
