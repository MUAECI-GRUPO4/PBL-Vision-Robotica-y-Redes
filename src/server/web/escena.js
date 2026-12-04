import { PUNTOS } from './puntos_krl.js';
import { PUNTA_A_BASE } from './piezas.js';

export function construirEscena(THREE, scene) {
  const baseDe = n => new THREE.Vector3(PUNTOS[n].punta[0], PUNTOS[n].punta[1], PUNTOS[n].punta[2] - PUNTA_A_BASE);
  const pick = baseDe('xp_pieza');
  const buena = baseDe('xplace_good_original');
  const mala = baseDe('xplace_bad_original');
  const camPunta = new THREE.Vector3(...PUNTOS.xp_cam_init.punta);
  const Z_BANDA = 0.80;
  const CINTA_PICK_LOCAL = 0.40;
  const CINTA_Y = pick.y + CINTA_PICK_LOCAL;
  const sepPilas = mala.clone().sub(buena);
  const angMesa = Math.atan2(sepPilas.x, -sepPilas.y);
  const centroMesa = buena.clone().add(mala).multiplyScalar(0.5);
  const MESA_X_LOCAL = 0.33;
  const ANCLAS = {
    recogida: new THREE.Vector3(pick.x, pick.y, Z_BANDA),
    camara: camPunta,
    pilaOK: buena,
    pilaNOK: mala,
    cinta: { x: pick.x, yMin: CINTA_Y - 0.65, yMax: CINTA_Y + 0.65, semi: 0.17, zTop: Z_BANDA, vel: 0.2, sensorY: pick.y },
    mesa: { x: centroMesa.x, y: centroMesa.y, ang: angMesa, hx: 0.21, hy: 0.26, zTop: buena.z },
    pilas: [{ x: buena.x, y: buena.y, zBase: buena.z }, { x: mala.x, y: mala.y, zBase: mala.z }]
  };

  const matChapa = new THREE.MeshStandardMaterial({ color: 0xe9e7df, roughness: 0.45, metalness: 0.15 });
  const matAlum = new THREE.MeshStandardMaterial({ color: 0xd5d8db, roughness: 0.35, metalness: 0.65 });
  const matNegro = new THREE.MeshStandardMaterial({ color: 0x1e2124, roughness: 0.55, metalness: 0.2 });
  const matAmarillo = new THREE.MeshStandardMaterial({ color: 0xf2c200, roughness: 0.4, metalness: 0.1 });
  const matGris = new THREE.MeshStandardMaterial({ color: 0x6c727a, roughness: 0.5, metalness: 0.4 });
  const matPlata = new THREE.MeshStandardMaterial({ color: 0xc9ced6, roughness: 0.22, metalness: 0.85 });

  function caja(w, d, h, material) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, d, h), material);
    m.castShadow = true;
    m.receiveShadow = true;
    return m;
  }

  function poner(padre, obj, x, y, z) {
    obj.position.set(x, y, z);
    padre.add(obj);
    return obj;
  }

  function etiquetar(grupo, nombre, etiqueta) {
    grupo.name = nombre;
    grupo.userData.etiqueta = etiqueta;
    return grupo;
  }

  function texCanvas(w, h, dibujar, repX = 1, repY = 1) {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    dibujar(c.getContext('2d'), w, h);
    const tex = new THREE.CanvasTexture(c);
    if (THREE.SRGBColorSpace) tex.colorSpace = THREE.SRGBColorSpace;
    if (repX !== 1 || repY !== 1) {
      tex.wrapS = THREE.RepeatWrapping;
      tex.wrapT = THREE.RepeatWrapping;
      tex.repeat.set(repX, repY);
    }
    return tex;
  }

  function placaTexto(w, h, texto, bg = '#15181c', fg = '#f2f4f7', tam = 36) {
    const tex = texCanvas(256, 96, (ctx, cw, ch) => {
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, cw, ch);
      ctx.strokeStyle = '#4a5058';
      ctx.lineWidth = 4;
      ctx.strokeRect(4, 4, cw - 8, ch - 8);
      ctx.fillStyle = fg;
      ctx.font = `bold ${tam}px sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(texto, cw / 2, ch / 2);
    });
    const m = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshStandardMaterial({ map: tex, roughness: 0.45, metalness: 0.1 })
    );
    return m;
  }

  function pataAngulo(padre, x, y, h, sx = 1, sy = 1, mat = matChapa) {
    const ala = 0.04;
    const esp = 0.006;
    poner(padre, caja(ala, esp, h, mat), x + sx * (ala / 2 - esp / 2), y, h / 2);
    poner(padre, caja(esp, ala, h, mat), x, y + sy * (ala / 2 - esp / 2), h / 2);
  }

  function crearCable(puntos, radio, color) {
    const curva = new THREE.CatmullRomCurve3(puntos.map(p => new THREE.Vector3(p[0], p[1], p[2])));
    const m = new THREE.Mesh(
      new THREE.TubeGeometry(curva, 24, radio, 8, false),
      new THREE.MeshStandardMaterial({ color, roughness: 0.6, metalness: 0.1 })
    );
    m.castShadow = true;
    return m;
  }

  function crearSuelo() {
    const texBaldosas = texCanvas(128, 128, (ctx, w, h) => {
      ctx.fillStyle = '#bfc2c6';
      ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = '#9ea3a9';
      ctx.lineWidth = 3;
      ctx.strokeRect(1.5, 1.5, w - 3, h - 3);
    }, 9 / 0.4, 8 / 0.4);

    const baldosas = new THREE.Mesh(
      new THREE.PlaneGeometry(9, 8),
      new THREE.MeshStandardMaterial({ map: texBaldosas, roughness: 0.85, metalness: 0.05 })
    );
    baldosas.position.set(0.4, 0, 0);
    scene.add(baldosas);

    const suelo = new THREE.Mesh(
      new THREE.PlaneGeometry(9, 8),
      new THREE.ShadowMaterial({ opacity: 0.35 })
    );
    suelo.position.set(0.4, 0, 0.001);
    suelo.receiveShadow = true;
    scene.add(suelo);
  }

  function crearJaula() {
    const g = etiquetar(new THREE.Group(), 'jaula', 'Jaula de seguridad');
    const X0 = -1.9, X1 = 2.3, Y0 = -2.1, Y1 = 2.4, H = 2.0;
    const matMarco = new THREE.MeshStandardMaterial({ color: 0xd5d8db, roughness: 0.4, metalness: 0.6 });
    const matZocalo = new THREE.MeshStandardMaterial({ color: 0xc9ccd0, roughness: 0.5, metalness: 0.4 });

    const texMalla = texCanvas(32, 32, (ctx, w, h) => {
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = '#a3aab3';
      ctx.fillRect(0, 0, w, 2);
      ctx.fillRect(0, 0, 2, h);
    }, 1, 1);
    texMalla.wrapS = texMalla.wrapT = THREE.RepeatWrapping;
    const matMalla = new THREE.MeshStandardMaterial({
      map: texMalla, transparent: true, alphaTest: 0.4, side: THREE.DoubleSide, roughness: 0.6, metalness: 0.3
    });

    const panel = (ancho) => {
      const p = new THREE.Group();
      const alto = H - 0.2;
      const malla = new THREE.Mesh(new THREE.PlaneGeometry(ancho - 0.06, alto - 0.06), matMalla.clone());
      malla.material.map = texMalla.clone();
      malla.material.map.needsUpdate = true;
      malla.material.map.wrapS = malla.material.map.wrapT = THREE.RepeatWrapping;
      malla.material.map.repeat.set((ancho - 0.06) / 0.05, (alto - 0.06) / 0.05);
      malla.rotation.x = Math.PI / 2;
      poner(p, malla, 0, 0, 0.2 + alto / 2);
      poner(p, caja(ancho, 0.03, 0.03, matMarco), 0, 0, H - 0.015);
      poner(p, caja(ancho, 0.03, 0.03, matMarco), 0, 0, 0.215);
      poner(p, caja(0.03, 0.03, alto, matMarco), -ancho / 2 + 0.015, 0, 0.2 + alto / 2);
      poner(p, caja(0.03, 0.03, alto, matMarco), ancho / 2 - 0.015, 0, 0.2 + alto / 2);
      poner(p, caja(ancho, 0.02, 0.2, matZocalo), 0, 0, 0.1);
      return p;
    };

    const lado = (x0, y0, x1, y1, n, puerta = -1) => {
      const largo = Math.hypot(x1 - x0, y1 - y0);
      const ang = Math.atan2(y1 - y0, x1 - x0);
      const ancho = largo / n;
      for (let k = 0; k < n; k++) {
        const t = (k + 0.5) / n;
        const p = panel(ancho);
        p.position.set(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, 0);
        p.rotation.z = ang;
        g.add(p);
        if (k === puerta) {
          poner(p, caja(0.03, 0.05, 0.3, matNegro), ancho / 2 - 0.12, -0.04, 1.0);
          poner(p, caja(ancho, 0.02, 0.03, matMarco), 0, 0, 1.0);
        }
      }
    };
    lado(X0, Y0, X1, Y0, 5, 2);
    lado(X1, Y0, X1, Y1, 5);
    lado(X1, Y1, X0, Y1, 5);
    lado(X0, Y1, X0, Y0, 5);

    const poste = (x, y) => poner(g, caja(0.06, 0.06, H, matMarco), x, y, H / 2);
    const nx = 5, ny = 5;
    for (let i = 0; i <= nx; i++) {
      poste(X0 + ((X1 - X0) * i) / nx, Y0);
      poste(X0 + ((X1 - X0) * i) / nx, Y1);
    }
    for (let k = 1; k < ny; k++) {
      poste(X0, Y0 + ((Y1 - Y0) * k) / ny);
      poste(X1, Y0 + ((Y1 - Y0) * k) / ny);
    }

    return g;
  }

  function crearCinta() {
    const g = etiquetar(new THREE.Group(), 'cinta', 'Cinta transportadora');
    g.position.set(pick.x, CINTA_Y, 0);
    g.rotation.z = -Math.PI / 2;

    const texBanda = texCanvas(64, 64, (ctx, w, h) => {
      ctx.fillStyle = '#1d3557';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = '#25426b';
      ctx.fillRect(0, 0, 6, h);
      ctx.fillStyle = '#172a46';
      ctx.fillRect(32, 0, 4, h);
    }, 18, 4);

    const matBanda = new THREE.MeshStandardMaterial({ map: texBanda, roughness: 0.75, metalness: 0.05 });
    poner(g, caja(1.30, 0.36, 0.02, matBanda), 0, 0, 0.79);

    for (const rx of [-0.65, 0.65]) {
      const rodillo = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.038, 0.37, 20), matGris);
      rodillo.castShadow = true;
      rodillo.receiveShadow = true;
      poner(g, rodillo, rx, 0, 0.762);
    }

    poner(g, caja(1.34, 0.02, 0.05, matChapa), 0, -0.19, 0.805);
    poner(g, caja(1.34, 0.02, 0.05, matChapa), 0, 0.19, 0.805);
    poner(g, caja(1.32, 0.38, 0.05, matChapa), 0, 0, 0.755);

    pataAngulo(g, -0.58, -0.18, 0.73, 1, 1);
    pataAngulo(g, 0.58, -0.18, 0.73, -1, 1);
    pataAngulo(g, -0.58, 0.18, 0.73, 1, -1);
    pataAngulo(g, 0.58, 0.18, 0.73, -1, -1);

    poner(g, caja(1.16, 0.03, 0.03, matChapa), 0, -0.17, 0.24);
    poner(g, caja(1.16, 0.03, 0.03, matChapa), 0, 0.17, 0.24);
    poner(g, caja(0.03, 0.34, 0.03, matChapa), -0.58, 0, 0.24);
    poner(g, caja(0.03, 0.34, 0.03, matChapa), 0.58, 0, 0.24);

    poner(g, caja(0.12, 0.10, 0.12, matChapa), 0.60, 0.24, 0.72);
    const motor = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 0.2, 20), matChapa);
    motor.rotation.x = Math.PI / 2;
    motor.castShadow = true;
    poner(g, motor, 0.60, 0.39, 0.72);

    const guia = caja(1.2, 0.022, 0.03, matAlum);
    guia.rotation.z = THREE.MathUtils.degToRad(-12);
    poner(g, guia, 0, 0.09, 0.825);
    poner(g, caja(0.02, 0.02, 0.035, matAlum), -0.45, 0.185, 0.80);
    poner(g, caja(0.02, 0.02, 0.035, matAlum), 0.45, -0.007, 0.80);

    const placa = placaTexto(0.15, 0.05, 'INALI', '#111418', '#ffffff', 42);
    placa.rotation.x = Math.PI / 2;
    poner(g, placa, 0, -0.202, 0.755);

    return g;
  }

  function crearZapata() {
    const g = etiquetar(new THREE.Group(), 'zapata', 'Zapata del robot');
    const matZapata = new THREE.MeshStandardMaterial({ color: 0x4a3f35, roughness: 0.6, metalness: 0.5 });
    poner(g, caja(0.9, 0.9, 0.043, matZapata), 0, 0, 0.0215);

    const geoTornillo = new THREE.CylinderGeometry(0.018, 0.018, 0.014, 6);
    geoTornillo.rotateX(Math.PI / 2);
    for (const x of [-0.38, 0.38]) {
      for (const y of [-0.38, 0.38]) {
        const t = new THREE.Mesh(geoTornillo, matGris);
        t.castShadow = true;
        poner(g, t, x, y, 0.05);
      }
    }
    return g;
  }

  function crearTorno() {
    const g = etiquetar(new THREE.Group(), 'torno', 'Torno / Centro de mecanizado');
    g.position.set(0.3, 1.75, 0);

    poner(g, caja(1.56, 0.65, 0.14, matNegro), 0, 0.10, 0.07);

    const perfil = new THREE.Shape();
    perfil.moveTo(-0.425, 0.14);
    perfil.lineTo(0.425, 0.14);
    perfil.lineTo(0.425, 1.15);
    perfil.lineTo(-0.18, 1.15);
    perfil.lineTo(-0.425, 0.55);
    perfil.closePath();

    const geoCuerpo = new THREE.ExtrudeGeometry(perfil, { depth: 1.6, bevelEnabled: false });
    geoCuerpo.translate(0, 0, -0.8);
    geoCuerpo.rotateX(Math.PI / 2);
    geoCuerpo.rotateZ(Math.PI / 2);
    const cuerpo = new THREE.Mesh(geoCuerpo, matChapa);
    cuerpo.castShadow = true;
    cuerpo.receiveShadow = true;
    g.add(cuerpo);

    const ang = -Math.atan2(0.245, 0.60);
    const ventanaGrp = new THREE.Group();
    ventanaGrp.position.set(0, -0.305, 0.85);
    ventanaGrp.rotation.x = ang;

    const fondoVentana = new THREE.Mesh(
      new THREE.BoxGeometry(1.04, 0.008, 0.36),
      new THREE.MeshStandardMaterial({ color: 0x0b0e12, roughness: 0.9 })
    );
    poner(ventanaGrp, fondoVentana, 0, 0.002, 0);

    const cristal = new THREE.Mesh(
      new THREE.BoxGeometry(1.04, 0.012, 0.36),
      new THREE.MeshStandardMaterial({
        color: 0x15191d,
        transparent: true,
        opacity: 0.85,
        roughness: 0.15,
        metalness: 0.2
      })
    );
    poner(ventanaGrp, cristal, 0, -0.006, 0);

    poner(ventanaGrp, caja(1.10, 0.02, 0.03, matAlum), 0, -0.01, 0.195);
    poner(ventanaGrp, caja(1.10, 0.02, 0.03, matAlum), 0, -0.01, -0.195);
    poner(ventanaGrp, caja(0.03, 0.02, 0.36, matAlum), -0.535, -0.01, 0);
    poner(ventanaGrp, caja(0.03, 0.02, 0.36, matAlum), 0.535, -0.01, 0);
    g.add(ventanaGrp);

    poner(g, caja(0.09, 0.07, 0.09, matAmarillo), -0.66, -0.45, 0.42);
    const matRojo = new THREE.MeshStandardMaterial({ color: 0xd92626, roughness: 0.35, metalness: 0.1 });
    const seta = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.024, 0.025, 18), matRojo);
    seta.castShadow = true;
    poner(g, seta, -0.66, -0.495, 0.42);

    const placa = placaTexto(0.20, 0.08, 'INALI', '#111418', '#ffffff', 42);
    placa.rotation.x = Math.PI / 2;
    poner(g, placa, 0.48, -0.428, 0.36);

    return g;
  }

  function crearPiramide() {
    const g = etiquetar(new THREE.Group(), 'piramide', 'Pirámide de referencia');
    g.position.set(-1.3, 1.25, 0);

    const rTop = 0.26 / Math.SQRT2;
    const rBot = 0.70 / Math.SQRT2;
    const geoPir = new THREE.CylinderGeometry(rTop, rBot, 0.95, 4);
    geoPir.rotateY(Math.PI / 4);
    geoPir.rotateX(Math.PI / 2);
    const pir = new THREE.Mesh(geoPir, matChapa);
    pir.castShadow = true;
    pir.receiveShadow = true;
    poner(g, pir, 0, 0, 0.475);

    const plato = new THREE.Mesh(new THREE.CylinderGeometry(0.10, 0.10, 0.05, 8), matGris);
    plato.rotation.x = Math.PI / 2;
    plato.castShadow = true;
    plato.receiveShadow = true;
    poner(g, plato, 0, 0, 0.975);

    const disco = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.075, 0.008, 24), matPlata);
    disco.rotation.x = Math.PI / 2;
    disco.castShadow = true;
    poner(g, disco, 0, 0, 1.004);

    const angCara = Math.atan2(0.22, 0.95);
    const placa = placaTexto(0.14, 0.05, 'INALI', '#111418', '#ffffff', 40);
    placa.rotation.x = Math.PI / 2 - angCara;
    poner(g, placa, 0, -(0.35 - 0.22 * (0.45 / 0.95)) - 0.006, 0.45);

    return g;
  }

  function crearEstacionHerramientas() {
    const g = etiquetar(new THREE.Group(), 'estacion_herramientas', 'Estación de herramientas');
    g.position.set(centroMesa.x - MESA_X_LOCAL * Math.cos(angMesa), centroMesa.y - MESA_X_LOCAL * Math.sin(angMesa), 0);
    g.rotation.z = angMesa;

    const perfilBase = new THREE.Shape();
    perfilBase.moveTo(-0.22, 0);
    perfilBase.lineTo(0.22, 0);
    perfilBase.lineTo(0.10, 0.55);
    perfilBase.lineTo(-0.10, 0.55);
    perfilBase.closePath();

    const geoBase = new THREE.ExtrudeGeometry(perfilBase, { depth: 0.46, bevelEnabled: false });
    geoBase.translate(0, 0, -0.23);
    geoBase.rotateX(Math.PI / 2);
    const base = new THREE.Mesh(geoBase, matChapa);
    base.castShadow = true;
    base.receiveShadow = true;
    g.add(base);

    const altoMesa = buena.z - 0.01;
    poner(g, caja(0.42, 0.52, altoMesa, matChapa), MESA_X_LOCAL, 0, altoMesa / 2);
    poner(g, caja(0.42, 0.52, 0.01, matGris), MESA_X_LOCAL, 0, altoMesa + 0.005);
    poner(g, caja(0.20, 0.55, 0.70, matChapa), 0, 0, 0.90);

    const rotularX = (texto, y, z) => {
      const m = placaTexto(0.23, 0.065, texto, '#f5f5f2', '#16181c', 28);
      m.rotation.x = Math.PI / 2;
      m.rotation.z = Math.PI / 2;
      poner(g, m, 0.103, y, z);
    };
    rotularX('PULIDORA', 0.135, 1.15);
    rotularX('SOLDADURA', -0.135, 1.15);

    poner(g, caja(0.06, 0.05, 0.03, matAlum), 0.13, 0.135, 1.01);
    const cono = new THREE.Mesh(new THREE.CylinderGeometry(0.026, 0.008, 0.22, 16), matNegro);
    cono.rotation.x = Math.PI / 2;
    cono.castShadow = true;
    poner(g, cono, 0.15, 0.135, 0.90);

    poner(g, caja(0.06, 0.05, 0.03, matAlum), 0.13, -0.135, 1.01);
    const cuerpoSold = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, 0.16, 16), matNegro);
    cuerpoSold.rotation.x = Math.PI / 2;
    cuerpoSold.castShadow = true;
    poner(g, cuerpoSold, 0.15, -0.135, 0.93);
    const cabezal = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.012, 0.08, 16), matPlata);
    cabezal.rotation.x = Math.PI / 2;
    cabezal.castShadow = true;
    poner(g, cabezal, 0.15, -0.135, 0.81);

    poner(g, caja(0.10, 0.12, 0.15, matGris), 0.15, 0, 0.42);
    const texRayo = texCanvas(64, 64, (ctx, w, h) => {
      ctx.fillStyle = '#25292e';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = '#f2c200';
      ctx.beginPath();
      ctx.moveTo(32, 6);
      ctx.lineTo(58, 54);
      ctx.lineTo(6, 54);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = '#111';
      ctx.beginPath();
      ctx.moveTo(34, 19);
      ctx.lineTo(25, 36);
      ctx.lineTo(33, 36);
      ctx.lineTo(29, 50);
      ctx.lineTo(40, 32);
      ctx.lineTo(32, 32);
      ctx.closePath();
      ctx.fill();
    });
    const rayo = new THREE.Mesh(
      new THREE.PlaneGeometry(0.08, 0.08),
      new THREE.MeshStandardMaterial({ map: texRayo, roughness: 0.4 })
    );
    rayo.rotation.x = Math.PI / 2;
    rayo.rotation.z = Math.PI / 2;
    poner(g, rayo, 0.202, 0, 0.42);

    return g;
  }

  function crearArmarioControl() {
    const g = etiquetar(new THREE.Group(), 'armario_control', 'Armario de control');
    g.position.set(1.75, -1.8, 0);
    g.rotation.z = Math.PI / 2;

    poner(g, caja(0.60, 0.62, 1.50, matNegro), 0, 0, 0.75);

    const texRejilla = texCanvas(128, 128, (ctx, w, h) => {
      ctx.fillStyle = '#1b1e22';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = '#0e1013';
      for (let y = 10; y < h - 8; y += 12) ctx.fillRect(10, y, w - 20, 6);
    });
    const rejilla = new THREE.Mesh(
      new THREE.PlaneGeometry(0.36, 0.28),
      new THREE.MeshStandardMaterial({ map: texRejilla, roughness: 0.7 })
    );
    rejilla.rotation.x = Math.PI / 2;
    poner(g, rejilla, 0, -0.312, 0.35);

    const mando = new THREE.Group();
    poner(mando, caja(0.18, 0.05, 0.22, matAmarillo), 0, 0, 0);
    poner(mando, caja(0.12, 0.01, 0.09, matNegro), 0, -0.026, 0.03);
    poner(mando, caja(0.12, 0.02, 0.02, matAmarillo), 0, -0.015, 0.13);
    poner(mando, caja(0.02, 0.02, 0.04, matAmarillo), -0.05, -0.015, 0.11);
    poner(mando, caja(0.02, 0.02, 0.04, matAmarillo), 0.05, -0.015, 0.11);
    poner(g, mando, -0.12, -0.34, 1.05);

    const rackX = 0.42;
    const rackMat = matChapa;
    poner(g, caja(0.035, 0.035, 1.28, rackMat), rackX - 0.09, -0.18, 0.64);
    poner(g, caja(0.035, 0.035, 1.28, rackMat), rackX + 0.09, -0.18, 0.64);
    poner(g, caja(0.035, 0.035, 1.28, rackMat), rackX - 0.09, 0.18, 0.64);
    poner(g, caja(0.035, 0.035, 1.28, rackMat), rackX + 0.09, 0.18, 0.64);
    for (const z of [0.15, 0.70, 1.25]) {
      poner(g, caja(0.22, 0.40, 0.03, rackMat), rackX, 0, z);
    }

    const colores = [
      0x181a1d, 0x3b4048, 0x181a1d, 0x555b64, 0x2e8b57, 0x181a1d,
      0x3b4048, 0x181a1d, 0x4b515a, 0x181a1d, 0x3b4048, 0x181a1d
    ];
    for (let i = 0; i < 12; i++) {
      const cy = -0.14 + (i / 11) * 0.28;
      const cx = rackX + (i % 2 === 0 ? -0.03 : 0.03);
      g.add(crearCable([
        [cx - 0.08, cy, 1.18],
        [cx + 0.04, cy, 0.90],
        [cx + 0.06, cy, 0.42],
        [cx + 0.08, cy, 0.02]
      ], 0.009, colores[i]));
    }

    return g;
  }

  function crearArmarioKuka() {
    const g = etiquetar(new THREE.Group(), 'armario_kuka', 'Armario KUKA');
    g.position.set(1.15, -1.85, 0);
    g.rotation.z = Math.PI;
    const matNaranja = new THREE.MeshStandardMaterial({ color: 0xe8641b, roughness: 0.42, metalness: 0.15 });
    poner(g, caja(0.5, 0.5, 1.0, matNaranja), 0, 0, 0.50);
    poner(g, caja(0.46, 0.46, 0.04, matNegro), 0, 0, 0.02);
    const placa = placaTexto(0.18, 0.05, 'KUKA', '#111418', '#e8641b', 40);
    placa.rotation.x = Math.PI / 2;
    poner(g, placa, 0, -0.253, 0.85);
    return g;
  }

  function crearCamara() {
    const g = etiquetar(new THREE.Group(), 'camara', 'Cámara y panel de luz');
    g.position.set(camPunta.x + PUNTA_A_BASE + 0.25 - 1.474, camPunta.y, 0);

    poner(g, caja(0.05, 0.05, 1.42, matAlum), 1.90, 0, 0.71);
    poner(g, caja(0.18, 0.18, 0.02, matAlum), 1.90, 0, 0.01);
    poner(g, caja(0.38, 0.04, 0.04, matAlum), 1.71, 0, 1.25);

    poner(g, caja(0.04, 0.30, 0.30, matChapa), 1.50, 0, 1.25);
    const matEmisivo = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      emissive: 0xffffff,
      emissiveIntensity: 1.8,
      roughness: 0.2
    });
    poner(g, new THREE.Mesh(new THREE.BoxGeometry(0.006, 0.26, 0.26), matEmisivo), 1.479, 0, 1.25);

    const matEsquina = new THREE.MeshStandardMaterial({ color: 0xf29a1f, roughness: 0.4, metalness: 0.1 });
    for (const y of [-0.132, 0.132]) {
      for (const z of [1.118, 1.382]) {
        poner(g, caja(0.046, 0.042, 0.042, matEsquina), 1.50, y, z);
      }
    }

    const lente = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, 0.016, 20), matNegro);
    lente.rotation.z = Math.PI / 2;
    poner(g, lente, 1.474, 0, 1.25);

    const cuerpoCam = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.18, 20), matNegro);
    cuerpoCam.rotation.z = Math.PI / 2;
    cuerpoCam.castShadow = true;
    poner(g, cuerpoCam, 1.61, 0, 1.25);

    for (const dy of [-0.015, 0, 0.015]) {
      g.add(crearCable([
        [1.69, dy, 1.24],
        [1.82, dy * 1.4, 1.18],
        [1.88, dy * 1.6, 0.65],
        [1.92, dy * 2, 0.015]
      ], 0.004, 0x1b6ca8));
    }

    const luz = new THREE.PointLight(0xeef6ff, 0.55, 2.5);
    luz.castShadow = false;
    poner(g, luz, 1.38, 0, 1.25);

    return g;
  }

  function crearCajaConSoporte(x, y) {
    const sub = new THREE.Group();
    sub.position.set(x, y, 0);

    pataAngulo(sub, -0.19, -0.14, 0.55, 1, 1, matGris);
    pataAngulo(sub, 0.19, -0.14, 0.55, -1, 1, matGris);
    pataAngulo(sub, -0.19, 0.14, 0.55, 1, -1, matGris);
    pataAngulo(sub, 0.19, 0.14, 0.55, -1, -1, matGris);
    poner(sub, caja(0.38, 0.28, 0.02, matGris), 0, 0, 0.54);

    poner(sub, caja(0.40, 0.30, 0.01, matAmarillo), 0, 0, 0.555);
    poner(sub, caja(0.40, 0.01, 0.15, matAmarillo), 0, -0.145, 0.635);
    poner(sub, caja(0.40, 0.01, 0.15, matAmarillo), 0, 0.145, 0.635);
    poner(sub, caja(0.01, 0.28, 0.15, matAmarillo), -0.195, 0, 0.635);
    poner(sub, caja(0.01, 0.28, 0.15, matAmarillo), 0.195, 0, 0.635);

    return sub;
  }

  function crearCajasAmarillas() {
    const g = etiquetar(new THREE.Group(), 'cajas_amarillas', 'Cajas OK / NOK');
    g.add(crearCajaConSoporte(0.15, 0.95));
    g.add(crearCajaConSoporte(-0.50, 0.95));
    return g;
  }

  function crearCablesSuelo() {
    const g = etiquetar(new THREE.Group(), 'cables_suelo', 'Cables de suelo');
    g.add(crearCable([[-0.35, -0.18, 0.03], [0.3, -0.9, 0.015], [1.0, -1.4, 0.015], [1.5, -1.7, 0.03]], 0.012, 0x181a1d));
    g.add(crearCable([[-0.32, -0.26, 0.03], [0.4, -1.0, 0.014], [1.1, -1.5, 0.014], [1.6, -1.8, 0.03]], 0.010, 0x2e8b57));
    g.add(crearCable([[-0.3, -0.25, 0.03], [-0.55, -0.55, 0.015], [-0.8, -0.8, 0.015], [centroMesa.x - MESA_X_LOCAL * Math.cos(angMesa), centroMesa.y - MESA_X_LOCAL * Math.sin(angMesa), 0.03]], 0.013, 0x181a1d));
    g.add(crearCable([[1.9, -1.5, 0.02], [2.1, -0.7, 0.014], [2.2, -0.1, 0.014], [camPunta.x + PUNTA_A_BASE + 0.25 - 1.474 + 1.9, camPunta.y, 0.02]], 0.010, 0x1b6ca8));
    g.add(crearCable([[-0.10, 0.35, 0.02], [0.0, 0.8, 0.014], [0.2, 1.1, 0.014], [0.3, 1.35, 0.02]], 0.011, 0x181a1d));
    return g;
  }

  crearSuelo();

  const ESCENA = [
    crearJaula(),
    crearCinta(),
    crearZapata(),
    crearTorno(),
    crearPiramide(),
    crearEstacionHerramientas(),
    crearArmarioControl(),
    crearArmarioKuka(),
    crearCamara(),
    crearCablesSuelo()
  ];

  for (const grupo of ESCENA) scene.add(grupo);

  return { ESCENA, ANCLAS };
}
