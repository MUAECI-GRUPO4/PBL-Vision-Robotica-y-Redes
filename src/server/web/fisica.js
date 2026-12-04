const G = 9.81;
const DT_MAX = 0.008;
const MAX_EN_CINTA = 5;
const MAX_PILA = 9;

export function crearFisica(THREE, scene, c) {
  const R = c.radio;
  const H = c.alto;
  const cinta = { ...c.cinta, corriendo: false };
  const mesa = c.mesa;
  const cm = Math.cos(mesa.ang);
  const sm = Math.sin(mesa.ang);
  const cuerpos = [];
  let tSpawn = 0;
  let tPilas = 0;

  function enMesa(x, y) {
    const dx = x - mesa.x;
    const dy = y - mesa.y;
    return Math.abs(dx * cm + dy * sm) <= mesa.hx && Math.abs(-dx * sm + dy * cm) <= mesa.hy;
  }

  function enCinta(x, y) {
    return Math.abs(x - cinta.x) <= cinta.semi && y >= cinta.yMin && y <= cinta.yMax;
  }

  function apoyo(x, y, base, excluir) {
    let z = 0;
    let tipo = 'suelo';
    if (enCinta(x, y)) { z = cinta.zTop; tipo = 'cinta'; }
    else if (enMesa(x, y)) { z = mesa.zTop; tipo = 'mesa'; }
    for (const q of cuerpos) {
      if (q === excluir) continue;
      const techo = q.p.z + H / 2;
      if (techo <= base + 0.015 && techo > z && Math.hypot(q.p.x - x, q.p.y - y) < R * 1.1) { z = techo; tipo = 'pieza'; }
    }
    return { z, tipo };
  }

  function anadir(pos, yaw = 0, vel = null) {
    const obj = c.crearPieza();
    const b = { obj, p: pos.clone(), v: vel ? vel.clone() : new THREE.Vector3(), yaw, tipo: null };
    obj.position.copy(b.p);
    obj.rotation.z = yaw;
    scene.add(obj);
    cuerpos.push(b);
    return b;
  }

  function quitar(b) {
    const i = cuerpos.indexOf(b);
    if (i >= 0) cuerpos.splice(i, 1);
    scene.remove(b.obj);
  }

  function techoEn(x, y) {
    return apoyo(x, y, Infinity, null).z;
  }

  function alPie(x, y, z) {
    let mejor = null;
    for (const b of cuerpos) {
      if (b.tipo !== 'cinta') continue;
      const d = Math.hypot(b.p.x - x, b.p.y - y);
      const alto = z - (b.p.z - H / 2);
      if (d < 0.03 && alto > -0.02 && alto < 0.04 && (!mejor || d < mejor.d)) mejor = { b, d };
    }
    return mejor && mejor.b;
  }

  function sub(dt) {
    const vBanda = cinta.corriendo ? -cinta.vel : 0;
    for (const b of cuerpos) {
      const base = b.p.z - H / 2;
      const s = apoyo(b.p.x, b.p.y, base, b);
      b.v.z -= G * dt;
      b.p.addScaledVector(b.v, dt);
      if (b.p.z - H / 2 <= s.z) {
        b.p.z = s.z + H / 2;
        b.v.z = b.v.z < -0.6 ? -b.v.z * 0.25 : 0;
        b.tipo = s.tipo;
      } else {
        b.tipo = null;
      }
      if (b.tipo === 'cinta') {
        const k = Math.min(1, 40 * dt);
        b.v.x -= b.v.x * k;
        b.v.y += (vBanda - b.v.y) * k;
        const lim = cinta.semi - R * 0.6;
        b.p.x = Math.max(cinta.x - lim, Math.min(cinta.x + lim, b.p.x));
      } else if (b.tipo) {
        const k = Math.exp(-8 * dt);
        b.v.x *= k;
        b.v.y *= k;
      }
    }
    for (let i = 0; i < cuerpos.length; i++) {
      for (let j = i + 1; j < cuerpos.length; j++) {
        const a = cuerpos[i];
        const b = cuerpos[j];
        if (Math.abs(a.p.z - b.p.z) >= H * 0.9) continue;
        const dx = b.p.x - a.p.x;
        const dy = b.p.y - a.p.y;
        const d = Math.hypot(dx, dy);
        if (d >= 2 * R || d < 1e-6) continue;
        const nx = dx / d;
        const ny = dy / d;
        const s = (2 * R - d) / 2;
        a.p.x -= nx * s; a.p.y -= ny * s;
        b.p.x += nx * s; b.p.y += ny * s;
        const vn = (b.v.x - a.v.x) * nx + (b.v.y - a.v.y) * ny;
        if (vn < 0) {
          const j2 = -(1 + 0.2) * vn / 2;
          a.v.x -= j2 * nx; a.v.y -= j2 * ny;
          b.v.x += j2 * nx; b.v.y += j2 * ny;
        }
      }
    }
  }

  function sembrarEnCinta(y, jitter = true) {
    const x = cinta.x + (jitter ? (Math.random() - 0.5) * 0.03 : 0);
    return anadir(new THREE.Vector3(x, y, cinta.zTop + H / 2), Math.random() * Math.PI * 2);
  }

  function limpiarPilas() {
    const por = new Map();
    for (const b of cuerpos) {
      if (b.tipo === 'cinta') continue;
      for (const pila of c.pilas) {
        if (Math.hypot(b.p.x - pila.x, b.p.y - pila.y) < R * 1.6 && b.p.z > mesa.zTop - 0.01) {
          if (!por.has(pila)) por.set(pila, []);
          por.get(pila).push(b);
        }
      }
    }
    for (const lista of por.values()) if (lista.length > MAX_PILA) lista.forEach(quitar);
  }

  function paso(dt) {
    const n = Math.max(1, Math.ceil(dt / DT_MAX));
    for (let i = 0; i < n; i++) sub(dt / n);
    const enSensor = cuerpos.some(b => b.tipo === 'cinta' && b.p.y <= cinta.sensorY + 0.003 && b.p.y >= cinta.sensorY - 0.03);
    cinta.corriendo = !enSensor;
    tSpawn += dt;
    if (cinta.corriendo && tSpawn > 2.5) {
      const enBanda = cuerpos.filter(b => enCinta(b.p.x, b.p.y));
      if (enBanda.length < MAX_EN_CINTA && !enBanda.some(b => b.p.y > cinta.yMax - 0.4)) {
        const b = sembrarEnCinta(cinta.yMax - 0.06);
        b.p.z += 0.12;
        tSpawn = 0;
      }
    }
    tPilas += dt;
    if (tPilas > 1) { tPilas = 0; limpiarPilas(); }
    for (const b of cuerpos) {
      b.obj.position.copy(b.p);
      b.obj.rotation.z = b.yaw;
    }
  }

  function poblarCinta() {
    for (let k = 0; k < 4; k++) sembrarEnCinta(cinta.sensorY + k * 0.3 + (k ? 0 : -0.001), k > 0);
    cinta.corriendo = false;
  }

  function sembrarPila(pila, n) {
    for (let k = 0; k < n; k++) {
      const b = anadir(new THREE.Vector3(pila.x, pila.y, pila.zBase + H * (k + 0.5)), Math.random() * Math.PI * 2);
      b.tipo = 'pieza';
    }
  }

  function vaciarPila(pila) {
    cuerpos.filter(b => b.tipo !== 'cinta' && b.p.z > mesa.zTop - 0.01 && Math.hypot(b.p.x - pila.x, b.p.y - pila.y) < R * 1.6).forEach(quitar);
  }

  return { cuerpos, cinta, anadir, quitar, techoEn, alPie, paso, poblarCinta, sembrarPila, vaciarPila };
}
