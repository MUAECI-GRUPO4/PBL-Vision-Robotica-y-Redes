export const DISCO_RADIO = 0.055;
export const DISCO_ALTO = 0.04;
export const PUNTA_A_BASE = 0.013;

function mat(THREE, color, extra = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.2, ...extra });
}

function sombra(obj) {
  obj.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
  return obj;
}

function caja(THREE, sx, sy, sz, material, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(sx, sy, sz), material);
  m.position.set(x, y, z);
  return m;
}

function cilindro(THREE, r, h, material, eje = 'z', x = 0, y = 0, z = 0, seg = 32) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, seg), material);
  if (eje === 'z') m.rotation.x = Math.PI / 2;
  else if (eje === 'x') m.rotation.z = Math.PI / 2;
  m.position.set(x, y, z);
  return m;
}

function tubo(THREE, puntos, radio, color) {
  const curva = new THREE.CatmullRomCurve3(puntos.map(p => new THREE.Vector3(...p)));
  return new THREE.Mesh(new THREE.TubeGeometry(curva, 24, radio, 6, false), mat(THREE, color, { roughness: 0.7 }));
}

export function crearPieza(THREE) {
  const R = DISCO_RADIO;
  const perfil = [
    [0.02, 0], [R * 0.9, 0], [R * 0.9, 0.006], [R, 0.006],
    [R, 0.012], [R * 0.93, 0.014], [R, 0.016], [R, 0.02],
    [R * 0.93, 0.022], [R, 0.024], [R, 0.028],
    [R * 0.93, 0.03], [R, 0.032], [R, 0.037],
    [R * 0.85, 0.037], [R * 0.85, 0.043], [R * 0.72, 0.043], [R * 0.72, 0.05],
    [0.02, 0.05],
  ].map(([r, z]) => new THREE.Vector2(r, z * (DISCO_ALTO / 0.05) - DISCO_ALTO / 2));
  const cuerpo = new THREE.Mesh(new THREE.LatheGeometry(perfil, 48), mat(THREE, 0xc3c7cb, { metalness: 0.85, roughness: 0.42 }));
  cuerpo.rotation.x = Math.PI / 2;
  cuerpo.material.side = THREE.DoubleSide;
  const g = new THREE.Group();
  g.name = 'Pieza (disco de aluminio)';
  g.add(cuerpo);
  const negro = mat(THREE, 0x1b1d20, { roughness: 0.9 });
  for (let i = 0; i < 6; i++) {
    const a = i * Math.PI / 3 + Math.PI / 6;
    const agujero = cilindro(THREE, 0.0045, 0.002, negro, 'z', Math.cos(a) * 0.036, Math.sin(a) * 0.036, DISCO_ALTO / 2 + 0.001, 12);
    g.add(agujero);
  }
  g.add(cilindro(THREE, 0.02, 0.002, negro, 'z', 0, 0, DISCO_ALTO / 2 + 0.001, 20));
  return sombra(g);
}

function pinzaParalela(THREE, largo) {
  const g = new THREE.Group();
  const beis = mat(THREE, 0xa8a38e, { metalness: 0.5, roughness: 0.45 });
  const negro = mat(THREE, 0x25282b, { roughness: 0.8 });
  const azul = mat(THREE, 0x1e4fa3, { roughness: 0.5 });
  g.add(caja(THREE, 0.075, 0.06, largo, beis, 0, 0, largo / 2));
  g.add(caja(THREE, 0.062, 0.003, 0.04, azul, 0, 0.0315, largo * 0.55));
  for (const lado of [-1, 1]) {
    g.add(caja(THREE, 0.012, 0.05, 0.034, negro, lado * 0.062, 0, largo + 0.017));
    g.add(caja(THREE, 0.04, 0.05, 0.012, negro, lado * 0.045, 0, largo + 0.012));
  }
  return g;
}

function etiqueta(THREE, texto, ancho, alto, fondo, tinta, tam) {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = Math.round(256 * alto / ancho);
  const x = c.getContext('2d');
  x.fillStyle = fondo;
  x.fillRect(0, 0, c.width, c.height);
  x.fillStyle = tinta;
  x.font = `bold ${tam}px system-ui, sans-serif`;
  x.textAlign = 'center';
  x.textBaseline = 'middle';
  x.fillText(texto, c.width / 2, c.height / 2 + 2);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return new THREE.Mesh(new THREE.PlaneGeometry(ancho, alto), new THREE.MeshStandardMaterial({ map: t, roughness: 0.5 }));
}

function pinzaRedonda(THREE) {
  const g = new THREE.Group();
  const plata = mat(THREE, 0xb7bcc1, { metalness: 0.8, roughness: 0.35 });
  const negro = mat(THREE, 0x25282b, { roughness: 0.8 });
  g.add(cilindro(THREE, 0.04, 0.055, plata, 'z', 0, 0, 0.0275, 32));
  g.add(cilindro(THREE, 0.032, 0.012, negro, 'z', 0, 0, 0.061, 24));
  const dedos = [0, 1, 2].map(k => {
    const a = k * 2 * Math.PI / 3 + Math.PI / 2;
    const d = caja(THREE, 0.01, 0.014, 0.04, negro, 0, 0, 0.087);
    d.rotation.z = a;
    g.add(d);
    return { d, a };
  });
  g.userData.abrir = f => dedos.forEach(({ d, a }) => {
    const r = 0.007 + 0.0075 * f;
    d.position.x = Math.cos(a) * r;
    d.position.y = Math.sin(a) * r;
  });
  g.userData.abrir(0);
  return g;
}

export function crearPinza(THREE) {
  const g = new THREE.Group();
  g.name = 'Pinza triple SCHUNK';
  const plata = mat(THREE, 0xb7bcc1, { metalness: 0.8, roughness: 0.35 });
  const acero = mat(THREE, 0x8d9096, { metalness: 0.7, roughness: 0.55 });
  const gris = mat(THREE, 0x7d8186, { metalness: 0.6, roughness: 0.5 });
  const negro = mat(THREE, 0x25282b, { roughness: 0.8 });
  g.add(cilindro(THREE, 0.075, 0.025, plata, 'z', 0, 0, 0.0125, 40));
  g.add(cilindro(THREE, 0.065, 0.03, acero, 'z', 0, 0, 0.04, 40));
  g.add(cilindro(THREE, 0.02, 0.015, plata, 'z', 0, 0, 0.0625, 20));
  g.add(caja(THREE, 0.11, 0.1, 0.045, gris, 0, 0, 0.0825));

  const perfil = new THREE.Shape();
  perfil.moveTo(-0.05, 0.105);
  perfil.lineTo(0.05, 0.105);
  perfil.lineTo(-0.05, 0.195);
  perfil.closePath();
  const geo = new THREE.ExtrudeGeometry(perfil, { depth: 0.085, bevelEnabled: false });
  geo.translate(0, 0, -0.0425);
  geo.rotateX(Math.PI / 2);
  g.add(new THREE.Mesh(geo, acero));

  const p3 = pinzaParalela(THREE, 0.05);
  p3.rotation.y = Math.PI / 4;
  p3.position.set(0.022, 0, 0.128);
  g.add(p3);
  const p1 = pinzaParalela(THREE, 0.05);
  p1.rotation.y = -Math.PI / 2;
  p1.position.set(-0.05, 0, 0.15);
  g.add(p1);
  const p2 = pinzaRedonda(THREE);
  p2.position.set(0, 0, 0.15);
  g.add(p2);
  g.userData.abrir = p2.userData.abrir;

  const azul = etiqueta(THREE, 'SCHUNK', 0.075, 0.03, '#1e4fa3', '#ffffff', 52);
  azul.position.set(0.0, -0.0431, 0.128);
  azul.rotation.set(Math.PI / 2, 0, 0);
  g.add(azul);
  for (const [txt, x, y, z, rx, ry] of [['PINZA 3', 0.03, -0.0431, 0.17, Math.PI / 2, 0], ['PINZA 1', -0.0505, -0.0431, 0.17, Math.PI / 2, 0], ['PINZA 2', 0, -0.0431, 0.2, Math.PI / 2, 0]]) {
    const t = etiqueta(THREE, txt, 0.04, 0.016, '#15171a', '#ffffff', 56);
    t.position.set(x, y, z);
    t.rotation.set(rx, ry, 0);
    g.add(t);
  }

  for (let i = 0; i < 5; i++) {
    g.add(tubo(THREE, [[0.05, -0.03 + i * 0.015, 0.1], [0.11, -0.05 + i * 0.02, 0.12], [0.1, -0.03 + i * 0.02, 0.07], [0.05, 0, 0.06]], 0.0045, 0x111214));
  }
  g.add(tubo(THREE, [[0.05, 0.04, 0.09], [0.12, 0.07, 0.11], [0.14, 0.04, 0.05], [0.055, 0.02, 0.07]], 0.007, 0xd9d6c8));
  const anclaTubo = new THREE.Object3D();
  anclaTubo.position.set(-0.06, -0.05, 0.08);
  g.add(anclaTubo);
  g.userData.anclaTubo = anclaTubo;
  g.add(tubo(THREE, [[-0.05, -0.02, 0.07], [-0.11, -0.06, 0.1], [-0.08, -0.07, 0.15], [-0.05, -0.03, 0.18]], 0.005, 0x15171a));

  const pinza2 = new THREE.Object3D();
  pinza2.name = 'puntaPinza2';
  pinza2.position.set(0, 0, 0.15 + 0.107);
  g.add(pinza2);
  g.userData.punta = pinza2;
  return sombra(g);
}

function textoINALI(THREE) {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 256;
  const x = c.getContext('2d');
  x.fillStyle = '#eceae4';
  x.fillRect(0, 0, 512, 256);
  x.fillStyle = '#c9261c';
  x.beginPath();
  x.ellipse(256, 128, 220, 70, 0, 0, Math.PI * 2);
  x.fill();
  x.fillStyle = '#ffffff';
  x.font = 'italic bold 84px system-ui, sans-serif';
  x.textAlign = 'center';
  x.textBaseline = 'middle';
  x.fillText('inali', 256, 132);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export function crearManguera(THREE, escena, anclaA, anclaB, { radio = 0.017, segmentos = 22, holgura = 1.2, color = 0x4a4f55 } = {}) {
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  anclaA.getWorldPosition(a);
  anclaB.getWorldPosition(b);
  const largo = Math.max(0.4, a.distanceTo(b) * holgura);
  const paso = largo / segmentos;
  const p = [];
  const previa = [];
  for (let i = 0; i <= segmentos; i++) {
    const q = a.clone().lerp(b, i / segmentos);
    q.z -= Math.sin(Math.PI * i / segmentos) * 0.15;
    p.push(q);
    previa.push(q.clone());
  }
  const material = mat(THREE, color, { roughness: 0.75, metalness: 0.1 });
  const geo = new THREE.CylinderGeometry(radio, radio, 1, 8);
  const tramos = [];
  for (let i = 0; i < segmentos; i++) {
    const m = new THREE.Mesh(geo, material);
    m.castShadow = true;
    escena.add(m);
    tramos.push(m);
  }
  const eje = new THREE.Vector3(0, 1, 0);
  const dir = new THREE.Vector3();
  const v = new THREE.Vector3();
  const rozamiento = 0.985;
  const subpasos = 2;
  const g = -9.8;

  function actualizar(dt) {
    dt = Math.min(dt, 1 / 30) / subpasos;
    anclaA.getWorldPosition(a);
    anclaB.getWorldPosition(b);
    for (let s = 0; s < subpasos; s++) {
      for (let i = 1; i < segmentos; i++) {
        v.copy(p[i]).sub(previa[i]).multiplyScalar(rozamiento);
        previa[i].copy(p[i]);
        p[i].add(v);
        p[i].z += g * dt * dt;
      }
      p[0].copy(a);
      p[segmentos].copy(b);
      for (let it = 0; it < 10; it++) {
        for (let i = 0; i < segmentos; i++) {
          dir.copy(p[i + 1]).sub(p[i]);
          const d = dir.length() || 1e-6;
          const k = (d - paso) / d;
          const wa = i === 0 ? 0 : 0.5;
          const wb = i === segmentos - 1 ? 0 : 0.5;
          const total = wa + wb;
          if (!total) continue;
          p[i].addScaledVector(dir, k * wa / total);
          p[i + 1].addScaledVector(dir, -k * wb / total);
        }
        for (let i = 0; i < segmentos - 1; i++) {
          dir.copy(p[i + 2]).sub(p[i]);
          const d = dir.length() || 1e-6;
          const minimo = paso * 1.75;
          if (d < minimo && i > 0 && i + 2 < segmentos) {
            const k = (minimo - d) / d * 0.08;
            p[i].addScaledVector(dir, -k);
            p[i + 2].addScaledVector(dir, k);
          }
        }
        for (let i = 1; i < segmentos; i++) if (p[i].z < radio) p[i].z = radio;
      }
    }
    for (let i = 0; i < segmentos; i++) {
      dir.copy(p[i + 1]).sub(p[i]);
      const d = dir.length() || 1e-6;
      tramos[i].position.copy(p[i]).addScaledVector(dir, 0.5);
      tramos[i].scale.set(1, d * 1.04, 1);
      tramos[i].quaternion.setFromUnitVectors(eje, dir.multiplyScalar(1 / d));
    }
  }
  actualizar(0);
  return { actualizar };
}

export function accesoriosRobot(THREE, robot) {
  const antebrazo = robot.links && robot.links.link_3;
  if (!antebrazo) return null;
  const g = new THREE.Group();
  g.name = 'Motores A4-A6 y caja INALI';
  const negro = mat(THREE, 0x1e2124, { roughness: 0.6 });
  const amarillo = mat(THREE, 0xf2c200, { roughness: 0.6 });
  for (let i = 0; i < 3; i++) {
    const z = -0.02 + i * 0.105;
    g.add(caja(THREE, 0.2, 0.15, 0.09, negro, -0.2, 0, z));
    g.add(caja(THREE, 0.04, 0.152, 0.03, amarillo, -0.14, 0, z));
  }
  const caja_inali = caja(THREE, 0.5, 0.3, 0.09, mat(THREE, 0xe4e2dc, { roughness: 0.5 }), -0.22, 0, 0.29);
  g.add(caja_inali);
  const cartel = new THREE.Mesh(new THREE.PlaneGeometry(0.24, 0.12), new THREE.MeshBasicMaterial({ map: textoINALI(THREE) }));
  cartel.position.set(-0.22, -0.151, 0.29);
  cartel.rotation.x = Math.PI / 2;
  g.add(cartel);
  g.add(caja(THREE, 0.52, 0.32, 0.015, mat(THREE, 0xdfe9ee, { transparent: true, opacity: 0.45 }), -0.22, 0, 0.34));
  const racor = cilindro(THREE, 0.022, 0.04, negro, 'x', 0.05, 0, 0.29);
  g.add(racor);
  const anclaTubo = new THREE.Object3D();
  anclaTubo.position.set(0.075, 0, 0.29);
  g.add(anclaTubo);
  g.userData.anclaTubo = anclaTubo;
  antebrazo.add(sombra(g));
  return g;
}
