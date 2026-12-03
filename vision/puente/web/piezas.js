export const DISCO_RADIO = 0.055;
export const DISCO_ALTO = 0.05;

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
    [0.014, 0], [R * 0.9, 0], [R * 0.9, 0.006], [R, 0.006],
    [R, 0.012], [R * 0.93, 0.014], [R, 0.016], [R, 0.02],
    [R * 0.93, 0.022], [R, 0.024], [R, 0.028],
    [R * 0.93, 0.03], [R, 0.032], [R, 0.037],
    [R * 0.85, 0.037], [R * 0.85, 0.043], [R * 0.72, 0.043], [R * 0.72, 0.05],
    [0.014, 0.05],
  ].map(([r, z]) => new THREE.Vector2(r, z - DISCO_ALTO / 2));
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
  g.add(cilindro(THREE, 0.014, 0.002, negro, 'z', 0, 0, DISCO_ALTO / 2 + 0.001, 20));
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

export function crearPinza(THREE) {
  const g = new THREE.Group();
  g.name = 'Pinza triple SCHUNK';
  const plata = mat(THREE, 0xb7bcc1, { metalness: 0.8, roughness: 0.35 });
  const acero = mat(THREE, 0x959ba0, { metalness: 0.7, roughness: 0.5 });
  const beis = mat(THREE, 0xa8a38e, { metalness: 0.5, roughness: 0.45 });
  g.add(cilindro(THREE, 0.0625, 0.03, plata, 'z', 0, 0, 0.015));
  g.add(cilindro(THREE, 0.05, 0.045, beis, 'z', 0, 0, 0.0525));
  g.add(caja(THREE, 0.085, 0.085, 0.06, acero, 0, 0, 0.105));

  const abajo = pinzaParalela(THREE, 0.06);
  abajo.position.set(0, 0, 0.135);
  g.add(abajo);

  const lateral = pinzaParalela(THREE, 0.06);
  lateral.rotation.y = -Math.PI / 2;
  lateral.position.set(-0.04, 0, 0.1);
  g.add(lateral);

  const oblicua = pinzaParalela(THREE, 0.06);
  oblicua.rotation.y = Math.PI / 4;
  oblicua.position.set(0.035, 0, 0.115);
  g.add(oblicua);

  for (let i = 0; i < 4; i++) {
    g.add(tubo(THREE, [[0.04, -0.03 + i * 0.02, 0.1], [0.11, -0.04 + i * 0.025, 0.12], [0.1, -0.02 + i * 0.02, 0.04], [0.04, 0, 0.02]], 0.0045, 0x111214));
  }
  g.add(tubo(THREE, [[0.03, 0.045, 0.06], [0.1, 0.07, 0.1], [0.12, 0.05, 0.03], [0.03, 0.02, 0.02]], 0.005, 0x9ca3a8));
  g.add(tubo(THREE, [[-0.02, -0.04, 0.03], [-0.1, -0.08, 0.08], [-0.12, -0.03, 0.14], [-0.05, 0.0, 0.1]], 0.005, 0x15171a));
  g.add(cilindro(THREE, 0.011, 0.04, mat(THREE, 0xdfe6c8, { transparent: true, opacity: 0.8 }), 'x', 0.03, -0.075, 0.025, 12));

  const pinza2 = new THREE.Object3D();
  pinza2.name = 'puntaPinza2';
  pinza2.position.set(0, 0, 0.135 + 0.077);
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
  for (const dy of [-0.06, 0.06]) g.add(caja(THREE, 0.03, 0.03, 0.2, mat(THREE, 0x8c9096, { metalness: 0.6 }), -0.2, dy, 0.35));
  const caja_inali = caja(THREE, 0.5, 0.3, 0.09, mat(THREE, 0xe4e2dc, { roughness: 0.5 }), -0.3, 0, 0.45);
  g.add(caja_inali);
  const cartel = new THREE.Mesh(new THREE.PlaneGeometry(0.24, 0.12), new THREE.MeshBasicMaterial({ map: textoINALI(THREE) }));
  cartel.position.set(-0.3, -0.151, 0.45);
  cartel.rotation.x = Math.PI / 2;
  g.add(cartel);
  g.add(caja(THREE, 0.52, 0.32, 0.015, mat(THREE, 0xdfe9ee, { transparent: true, opacity: 0.45 }), -0.3, 0, 0.5));
  antebrazo.add(sombra(g));
  return g;
}
