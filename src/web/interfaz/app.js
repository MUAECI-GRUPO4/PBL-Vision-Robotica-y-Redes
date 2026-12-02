/* Interfaz web de la celda (tarea 1.7).
 * JS sin librerías + SVG en línea. Sondea GET /api/robot y dibuja la celda en dos
 * vistas ortogonales a escala (superior = X/Y, frontal = X/Z, en mm) a partir de una
 * misma pose 3D del robot.
 *
 * Distribución de la celda tomada de los croquis de planta y alzado del laboratorio
 * (≈ 2 mm por píxel del croquis; la base del KUKA mide ≈ 190 mm). El robot imita las
 * proporciones de un KUKA KR 4 R600 (alcance ≈ 600 mm); las medidas son aproximadas.
 *
 * La pose se *deduce del estado del ciclo* (cada estado corresponde a una estación).
 * Más adelante puede venir de la posición real (campo `position` de ROBOT_STATUS,
 * docs/contratos.md): solo cambia ponerDestino().
 *
 * Opciones en la URL:  ?movimiento=0       -> sin interpolación, el robot salta entre estaciones
 *                      ?tema=claro|oscuro  -> fija el tema
 */
(function () {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';
  var SONDEO_MS = 200;
  var MOVIMIENTO = !/[?&]movimiento=0/.test(location.search);
  var MS_TRASLADO = 1100;     // tiempo visual de traslado entre estaciones
  var MS_GIRO = 450;          // tiempo visual del giro de la pieza (eje 6)
  var ELEVACION = 120;        // mm que sube la pieza durante el traslado (visual)
  var PASO_GIRO = 15;         // grados por giro del eje 6 (docs/variables-krl.md)
  var MS_CINTA = 1400;        // tiempo que avanza la cinta tras recoger una pieza
  var PASO_CINTA = 120;       // separación entre piezas en la cinta (mm, múltiplo de las marcas de 60)
  var PIEZAS_CINTA = 5;       // pieza en el punto de recogida + 4 en cola (la última entra por el extremo)
  var SENTIDO_CINTA = -1;     // -1: las piezas avanzan hacia el extremo inferior izquierdo (como en el laboratorio); 1: al revés
  var ESTADOS_DESTELLO = [2]; // estados en los que parpadea la cámara (pide imágenes)
  var D2R = Math.PI / 180;

  // ---- robot: proporciones de un KUKA KR 4 R600 (mm, aproximadas)
  var KR = {
    radioBase: 93,    // pie fijo
    altoBase: 100,
    desfA2: 25,       // desplazamiento horizontal del eje 2 respecto al eje 1
    zA2: 330,         // altura del eje 2
    l1: 290,          // brazo (A2 -> A3)
    l2: 310,          // antebrazo (A3 -> muñeca A5)
    herramienta: 135  // muñeca -> centro de la pieza (brida + pinza + pasador)
  };

  // ---- celda (mm). Origen en el eje 1 del robot; X derecha, Y al fondo, Z arriba.
  var CELDA = { x0: -684, x1: 598, y0: -612, y1: 648 };
  var CINTA = { cx: 322, cy: -210, largo: 540, ancho: 90, ang: 59, altura: 270 };
  // punto de recogida: delante del tope, cerca del final de la cinta (en mm a lo largo de la cinta desde su centro)
  var DIST_TOPE_FINAL = 64;   // del centro de la pieza parada al final de la cinta
  var X_RECOGIDA = SENTIDO_CINTA * (CINTA.largo / 2 - DIST_TOPE_FINAL);
  var RECOGIDA = {
    x: CINTA.cx + X_RECOGIDA * Math.cos(CINTA.ang * D2R),
    y: CINTA.cy + X_RECOGIDA * Math.sin(CINTA.ang * D2R)
  };
  var CAMARA = { x: 598, y: 198, z: 448 };
  var PIEZA = { diametro: 60, alto: 20, agujero: 9 };   // pieza circular (disco) con agujero central de radio 9
  var PRESENTA = { x: 408, y: 135 };          // pieza delante del objetivo de la cámara

  // ---- estación de clasificación: mesa + bandeja con las dos pilas de piezas.
  // Todo se coloca respecto al centro de la bandeja y a su giro: cambiar cx/cy mueve la
  // estación entera y cambiar ang la gira (mesa, bandeja y pilas a la vez).
  // dx = a lo largo de la bandeja, dy = a lo ancho (mm, en los ejes propios de la estación).
  var CLASIF = {
    cx: -372, cy: -270,   // centro de la bandeja en la celda (mm)
    ang: -40,             // giro de la estación en grados (el croquis da ≈ -63; a -40 las pilas no se solapan en alzado)
    alto: 60,             // altura de la mesa
    bandeja: { largo: 172, ancho: 78, grueso: 10 },
    mesa: { dx: 10, dy: -113, largo: 268, ancho: 146 },
    pilas: {
      mala:  { dx: -48, dy: 0 },   // NOK, extremo de la bandeja más cercano al fondo de la celda
      buena: { dx: 48, dy: 0 }     // OK
    }
  };
  var MAX_PILA = 8;                // piezas dibujadas como máximo por pila (el número sigue contando)

  // de coordenadas de la estación (dx, dy) a coordenadas de la celda (x, y)
  function enCelda(dx, dy) {
    var a = CLASIF.ang * D2R, c = Math.cos(a), s = Math.sin(a);
    return { x: CLASIF.cx + dx * c - dy * s, y: CLASIF.cy + dx * s + dy * c };
  }
  var PILAS = {
    mala: enCelda(CLASIF.pilas.mala.dx, CLASIF.pilas.mala.dy),
    buena: enCelda(CLASIF.pilas.buena.dx, CLASIF.pilas.buena.dy)
  };
  var Z_PILA = CLASIF.alto + CLASIF.bandeja.grueso;   // altura de la base de las pilas

  // posición de la pieza (TCP) en cada estación; en las pilas, encima de la última pieza
  var EST = {
    cinta:  { x: RECOGIDA.x, y: RECOGIDA.y, z: CINTA.altura + PIEZA.alto / 2 },
    camara: { x: PRESENTA.x, y: PRESENTA.y, z: CAMARA.z, inclina: 90 }   // cara de la pieza hacia la cámara
  };
  function destino(nombre, enPila) {
    if (nombre !== 'buena' && nombre !== 'mala') return EST[nombre];
    var p = PILAS[nombre];
    return { x: p.x, y: p.y, z: Z_PILA + Math.min(enPila, MAX_PILA) * PIEZA.alto + PIEZA.alto / 2 };
  }
  var POSE_DE_ESTADO = { 0: 'cinta', 1: 'camara', 2: 'camara', 3: 'buena', 4: 'mala' };
  // la cámara mira hacia el punto de presentación
  var ANG_CAMARA = Math.atan2(PRESENTA.y - CAMARA.y, PRESENTA.x - CAMARA.x) / D2R;

  // ---- utilidades
  function $(id) { return document.getElementById(id); }
  function el(tag, attrs, padre) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (padre) padre.appendChild(e);
    return e;
  }
  function texto(padre, x, y, s, cls, extra) {
    var t = el('text', Object.assign({ x: x, y: y, class: cls || 'label', 'text-anchor': 'middle' }, extra || {}), padre);
    t.textContent = s;
    return t;
  }
  function limitar(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function suavizar(t) { return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2; }
  function hora(ts) { return new Date(ts * 1000).toLocaleTimeString([], { hour12: false }); }
  function escapar(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function f1(v) { return v.toFixed(1); }

  // grupo trasladado y girado (ángulo en grados, sentido matemático en el mundo)
  function grupo(padre, x, y, angMundo) {
    return el('g', { transform: 'translate(' + x + ' ' + y + ') rotate(' + (-(angMundo || 0)) + ')' }, padre);
  }
  // rectángulo girado en planta: centro (cx, cy) en mm del mundo
  function rectPlanta(padre, o, cls, rx) {
    var g = grupo(padre, o.cx, -o.cy, o.ang);
    el('rect', { x: -o.largo / 2, y: -o.ancho / 2, width: o.largo, height: o.ancho, rx: rx || 4, class: cls }, g);
    return g;
  }
  // extensión en X de un rectángulo girado (para el alzado)
  function extX(o) {
    var c = Math.abs(Math.cos(o.ang * D2R)), s = Math.abs(Math.sin(o.ang * D2R));
    var m = (o.largo * c + o.ancho * s) / 2;
    return [o.cx - m, o.cx + m];
  }
  function rejilla(svg, x0, y0, w, h, paso, cls) {
    var g = el('g', {}, svg);
    for (var x = Math.ceil(x0 / paso) * paso; x <= x0 + w; x += paso) el('line', { x1: x, y1: y0, x2: x, y2: y0 + h, class: cls }, g);
    for (var y = Math.ceil(y0 / paso) * paso; y <= y0 + h; y += paso) el('line', { x1: x0, y1: y, x2: x0 + w, y2: y, class: cls }, g);
  }

  // eslabón con forma de cápsula, dibujado en coordenadas locales a lo largo de +X
  // (así el degradado queda transversal al eslabón y da sensación de volumen)
  function capsula(L, r1, r2) {
    L = Math.max(L, 0.1);
    return 'M0 ' + (-r1) + 'L' + f1(L) + ' ' + (-r2) + 'A' + r2 + ' ' + r2 + ' 0 0 1 ' + f1(L) + ' ' + r2 +
      'L0 ' + r1 + 'A' + r1 + ' ' + r1 + ' 0 0 1 0 ' + (-r1) + 'Z';
  }
  function crearEslabon(padre, cls, r1, r2) {
    var g = el('g', {}, padre);
    return { g: g, p: el('path', { class: cls }, g), r1: r1, r2: r2 };
  }
  function ponerEslabon(e, a, b) {
    var dx = b[0] - a[0], dy = b[1] - a[1];
    e.g.setAttribute('transform', 'translate(' + f1(a[0]) + ' ' + f1(a[1]) + ') rotate(' + (Math.atan2(dy, dx) / D2R).toFixed(2) + ')');
    e.p.setAttribute('d', capsula(Math.hypot(dx, dy), e.r1, e.r2));
  }
  function centro(c, p) { c.setAttribute('cx', f1(p[0])); c.setAttribute('cy', f1(p[1])); }

  // ---- escenas fijas
  var sup = {}, fro = {};

  function crearCamaraSuperior(svg) {
    var g = el('g', { class: 'camera' }, svg);
    var a = grupo(g, CAMARA.x, -CAMARA.y, ANG_CAMARA);
    var dist = Math.hypot(PRESENTA.x - CAMARA.x, PRESENTA.y - CAMARA.y);
    el('polygon', { points: '108,-14 108,14 ' + f1(dist) + ',60 ' + f1(dist) + ',-60', class: 'cam-fov' }, a);
    el('rect', { x: -86, y: -14, width: 40, height: 28, class: 'alu-plano' }, a);              // soporte a la valla
    el('rect', { x: -60, y: -36, width: 120, height: 72, rx: 8, class: 'cam-body' }, a);
    el('rect', { x: 60, y: -24, width: 48, height: 48, rx: 4, class: 'cam-lens' }, a);
    el('rect', { x: 104, y: -26, width: 8, height: 52, rx: 2, class: 'cam-vidrio' }, a);
    el('circle', { cx: -38, cy: -20, r: 7, class: 'cam-led' }, a);
    return g;
  }

  function crearCamaraFrontal(svg) {
    var g = el('g', { class: 'camera' }, svg);
    var z = CAMARA.z, x = CAMARA.x;
    el('polygon', { points: (x - 108) + ',' + (-z - 10) + ' ' + (x - 108) + ',' + (-z + 10) + ' ' +
      (PRESENTA.x + 30) + ',' + (-z + 45) + ' ' + (PRESENTA.x + 30) + ',' + (-z - 45), class: 'cam-fov' }, g);
    el('rect', { x: x + 30, y: -z + 36, width: 22, height: z - 36, class: 'alu' }, g);         // poste
    el('rect', { x: x - 10, y: -14, width: 100, height: 14, rx: 2, class: 'mesa' }, g);         // pie
    el('rect', { x: x - 60, y: -z - 36, width: 120, height: 72, rx: 8, class: 'cam-body' }, g);
    el('rect', { x: x - 106, y: -z - 22, width: 48, height: 44, rx: 4, class: 'cam-lens' }, g);
    el('rect', { x: x - 112, y: -z - 24, width: 8, height: 48, rx: 2, class: 'cam-vidrio' }, g);
    el('circle', { cx: x + 38, cy: -z - 20, r: 7, class: 'cam-led' }, g);
    return g;
  }

  function crearSuperior() {
    var svg = $('vistaSuperior');
    rejilla(svg, -2400, -1400, 4800, 2800, 100, 'grid-line');

    // suelo de la celda con baldosas de 200 mm y vallado
    el('rect', { x: CELDA.x0, y: -CELDA.y1, width: CELDA.x1 - CELDA.x0, height: CELDA.y1 - CELDA.y0, class: 'suelo' }, svg);
    var gs = el('g', {}, svg);
    for (var x = CELDA.x0 + 200; x < CELDA.x1; x += 200) el('line', { x1: x, y1: -CELDA.y1, x2: x, y2: -CELDA.y0, class: 'suelo-linea' }, gs);
    for (var y = CELDA.y0 + 200; y < CELDA.y1; y += 200) el('line', { x1: CELDA.x0, y1: -y, x2: CELDA.x1, y2: -y, class: 'suelo-linea' }, gs);
    el('rect', { x: CELDA.x0, y: -CELDA.y1, width: CELDA.x1 - CELDA.x0, height: CELDA.y1 - CELDA.y0, class: 'valla' }, svg);
    [[CELDA.x0, CELDA.y0], [CELDA.x0, CELDA.y1], [CELDA.x1, CELDA.y0], [CELDA.x1, CELDA.y1]].forEach(function (p) {
      el('rect', { x: p[0] - 12, y: -p[1] - 12, width: 24, height: 24, class: 'valla-poste' }, svg);
    });

    // zona de trabajo del robot
    el('circle', { cx: 0, cy: 0, r: KR.desfA2 + KR.l1 + KR.l2 - 25, class: 'zona' }, svg);

    // estaciones que no se usan en este ciclo
    rectPlanta(svg, { cx: 14, cy: 426, largo: 500, ancho: 184, ang: 0 }, 'no-usada', 6);
    texto(svg, 14, -418, 'ESTACIÓN NO USADA', 'label-tenue');
    el('circle', { cx: -500, cy: -130, r: 38, class: 'no-usada' }, svg);
    texto(svg, -500, -190, 'NO USADA', 'label-tenue');

    // estación de clasificación: mesa, bandeja y las dos pilas (giran juntas con CLASIF.ang)
    var m = enCelda(CLASIF.mesa.dx, CLASIF.mesa.dy);
    rectPlanta(svg, { cx: m.x, cy: m.y, largo: CLASIF.mesa.largo, ancho: CLASIF.mesa.ancho, ang: CLASIF.ang }, 'mesa', 6);
    rectPlanta(svg, { cx: CLASIF.cx, cy: CLASIF.cy, largo: CLASIF.bandeja.largo, ancho: CLASIF.bandeja.ancho, ang: CLASIF.ang }, 'alu-plano', 4);
    ['mala', 'buena'].forEach(function (k) {
      var p = PILAS[k], r = PIEZA.diametro / 2, cls = k === 'buena' ? 'ok' : 'nok';
      el('circle', { cx: p.x, cy: -p.y, r: r + 7, class: 'pila-marca ' + cls }, svg);
      sup['pila_' + k] = el('circle', { cx: p.x, cy: -p.y, r: r, class: 'pieza en-pila ' + cls }, svg);
      sup['agujero_' + k] = el('circle', { cx: p.x, cy: -p.y, r: PIEZA.agujero, class: 'pieza-agujero' }, svg);
      var e = enCelda(CLASIF.pilas[k].dx + (k === 'buena' ? 85 : -85), CLASIF.pilas[k].dy);
      sup['cuenta_' + k] = texto(svg, e.x, -e.y + 9, k === 'buena' ? 'OK 0' : 'NOK 0', 'label-sm');
    });

    // cinta transportadora: perfil de aluminio, banda de goma, rodillos y tope
    var gc = grupo(svg, CINTA.cx, -CINTA.cy, CINTA.ang), L = CINTA.largo / 2, W = CINTA.ancho / 2;
    el('rect', { x: -L, y: -W, width: 2 * L, height: 2 * W, rx: 6, class: 'alu-plano' }, gc);
    el('rect', { x: -L + 18, y: -W + 10, width: 2 * L - 36, height: 2 * W - 20, class: 'banda' }, gc);
    el('rect', { x: -L + 4, y: -W + 8, width: 14, height: 2 * W - 16, rx: 7, class: 'rodillo' }, gc);
    el('rect', { x: L - 18, y: -W + 8, width: 14, height: 2 * W - 16, rx: 7, class: 'rodillo' }, gc);
    // lo que va sobre la banda (marcas y piezas) se recorta a la banda: las piezas entran por el extremo
    var clip = el('clipPath', { id: 'recorteBandaSup' }, gc);
    el('rect', { x: -L + 18, y: -W, width: 2 * L - 36, height: 2 * W }, clip);
    var sobreBanda = el('g', { 'clip-path': 'url(#recorteBandaSup)' }, gc);
    sup.marcas = el('g', {}, sobreBanda);
    for (var t = -L - 60; t < L; t += 60) {
      var punta = t + (SENTIDO_CINTA > 0 ? 20 : 0), cola = t + (SENTIDO_CINTA > 0 ? 0 : 20);
      el('path', { d: 'M ' + cola + ' -22 L ' + punta + ' 0 L ' + cola + ' 22', class: 'banda-marca' }, sup.marcas);
    }
    var rp = PIEZA.diametro / 2;
    sup.cinta = []; sup.cintaAgujero = [];
    for (var i = 0; i < PIEZAS_CINTA; i++) {
      sup.cinta.push(el('circle', { cy: 0, r: rp, class: 'pieza' }, sobreBanda));
      sup.cintaAgujero.push(el('circle', { cy: 0, r: PIEZA.agujero, class: 'pieza-agujero' }, sobreBanda));
    }
    // tope justo después del punto de recogida, cerca del final de la cinta
    el('rect', { x: SENTIDO_CINTA > 0 ? X_RECOGIDA + rp + 2 : X_RECOGIDA - rp - 12, y: -W, width: 10, height: 2 * W, class: 'tope' }, gc);
    texto(gc, 0, W + 38, 'CINTA', 'label-sm');   // fuera de la banda: la banda va llena de piezas

    sup.camara = crearCamaraSuperior(svg);
    texto(svg, CAMARA.x, -CAMARA.y - 64, 'CÁMARA', 'label-sm');

    // pie del robot (fijo)
    el('circle', { cx: 0, cy: 0, r: KR.radioBase, class: 'kr-base' }, svg);
    sup.robot = crearRobot(svg, 'superior');
  }

  function crearFrontal() {
    var svg = $('vistaFrontal');
    rejilla(svg, -2400, -2400, 4800, 2400, 100, 'grid-line');
    el('rect', { x: -2400, y: 0, width: 4800, height: 80, class: 'suelo-corte' }, svg);
    el('line', { x1: -2400, y1: 0, x2: 2400, y2: 0, class: 'floor' }, svg);

    // al fondo: estaciones no usadas y cámara
    el('rect', { x: -236, y: -250, width: 500, height: 250, rx: 4, class: 'no-usada-fondo' }, svg);
    el('rect', { x: -538, y: -210, width: 76, height: 210, rx: 4, class: 'no-usada-fondo' }, svg);
    fro.camara = crearCamaraFrontal(svg);
    fro.textoCamara = texto(svg, CAMARA.x, -CAMARA.z - 64, '', 'label-sm');

    // robot: pie fijo y columna del eje 1
    el('rect', { x: -KR.radioBase, y: -KR.altoBase, width: 2 * KR.radioBase, height: KR.altoBase, rx: 10, class: 'kr-base' }, svg);
    el('path', { d: 'M -78 ' + (-KR.altoBase) + ' L -64 ' + (-KR.zA2 + 30) + ' Q 0 ' + (-KR.zA2 - 62) + ' 64 ' + (-KR.zA2 + 30) +
      ' L 78 ' + (-KR.altoBase) + ' Z', class: 'kr-naranja-plano' }, svg);
    fro.robot = crearRobot(svg, 'frontal');

    // delante del robot: cinta y estación de clasificación con las pilas
    var xc = extX(CINTA), zt = CINTA.altura;
    el('rect', { x: xc[0] + 30, y: -zt + 60, width: 26, height: zt - 60, class: 'alu' }, svg);
    el('rect', { x: xc[1] - 56, y: -zt + 60, width: 26, height: zt - 60, class: 'alu' }, svg);
    el('rect', { x: xc[0] + 10, y: -14, width: 66, height: 14, rx: 2, class: 'mesa' }, svg);
    el('rect', { x: xc[1] - 76, y: -14, width: 66, height: 14, rx: 2, class: 'mesa' }, svg);
    el('rect', { x: xc[0], y: -zt, width: xc[1] - xc[0], height: 60, rx: 6, class: 'alu' }, svg);
    el('rect', { x: xc[0] + 8, y: -zt - 6, width: xc[1] - xc[0] - 16, height: 12, rx: 6, class: 'banda' }, svg);
    el('circle', { cx: xc[0] + 26, cy: -zt + 26, r: 20, class: 'rodillo' }, svg);
    el('circle', { cx: xc[1] - 26, cy: -zt + 26, r: 20, class: 'rodillo' }, svg);
    var clipF = el('clipPath', { id: 'recorteBandaFro' }, svg);
    el('rect', { x: xc[0] + 8, y: -zt - 200, width: xc[1] - xc[0] - 16, height: 200 }, clipF);
    var sobreBandaF = el('g', { 'clip-path': 'url(#recorteBandaFro)' }, svg);
    fro.cinta = [];
    for (var i = 0; i < PIEZAS_CINTA; i++) {
      fro.cinta.push(el('rect', { y: -zt - PIEZA.alto, width: PIEZA.diametro, height: PIEZA.alto, rx: 3, class: 'pieza' }, sobreBandaF));
    }
    texto(svg, CINTA.cx, 50, 'CINTA', 'label-sm');

    var mf = enCelda(CLASIF.mesa.dx, CLASIF.mesa.dy);
    var xm = extX({ cx: mf.x, cy: mf.y, largo: CLASIF.mesa.largo, ancho: CLASIF.mesa.ancho, ang: CLASIF.ang });
    var xb = extX({ cx: CLASIF.cx, cy: CLASIF.cy, largo: CLASIF.bandeja.largo, ancho: CLASIF.bandeja.ancho, ang: CLASIF.ang });
    el('rect', { x: xm[0], y: -CLASIF.alto, width: xm[1] - xm[0], height: CLASIF.alto, rx: 4, class: 'mesa' }, svg);
    el('rect', { x: xb[0], y: -Z_PILA, width: xb[1] - xb[0], height: CLASIF.bandeja.grueso, rx: 2, class: 'alu-plano' }, svg);
    // la pila que está más al fondo (Y mayor) se dibuja primero
    ['mala', 'buena'].sort(function (a, b) { return PILAS[b].y - PILAS[a].y; }).forEach(function (k) {
      fro['pila_' + k] = el('g', {}, svg);
    });
    fro.cuenta_mala = texto(svg, PILAS.mala.x - 10, 50, 'NOK 0', 'label-sm', { 'text-anchor': 'end' });
    fro.cuenta_buena = texto(svg, PILAS.buena.x + 10, 50, 'OK 0', 'label-sm', { 'text-anchor': 'start' });
  }

  // ---- robot (mismas piezas en las dos vistas; la torreta solo se ve girar en planta)
  function crearRobot(svg, vista) {
    var R = { vista: vista };
    var cuerpo = el('g', {}), herr = el('g', {});
    // en planta la herramienta queda debajo del brazo; en alzado, debajo de la muñeca
    if (vista === 'superior') { svg.appendChild(herr); svg.appendChild(cuerpo); }
    else { svg.appendChild(cuerpo); svg.appendChild(herr); }

    if (vista === 'superior') {
      R.torreta = el('g', {}, cuerpo);
      el('rect', { x: -66, y: -72, width: 156, height: 144, rx: 44, class: 'kr-naranja-plano' }, R.torreta);
      el('circle', { cx: 0, cy: 0, r: 40, class: 'kr-junta' }, R.torreta);
    }
    R.brazo = crearEslabon(cuerpo, 'kr-naranja', 50, 42);
    R.capA2 = el('circle', { r: 50, class: 'kr-junta' }, cuerpo);
    R.tapaA2 = el('circle', { r: 20, class: 'kr-tapa' }, cuerpo);
    R.motor = crearEslabon(cuerpo, 'kr-motor', 34, 30);
    R.antebrazo = crearEslabon(cuerpo, 'kr-naranja', 36, 27);
    R.capA3 = el('circle', { r: 40, class: 'kr-junta' }, cuerpo);
    R.tapaA3 = el('circle', { r: 15, class: 'kr-tapa' }, cuerpo);
    R.capA5 = el('circle', { r: 27, class: 'kr-junta' }, cuerpo);

    // herramienta: se calcula en 3D y se proyecta (la muñeca se inclina en la cámara)
    R.herr = herr;
    R.disco = el('g', {}, herr);                       // pieza circular: cara de atrás, canto y cara de delante
    R.caraAtras = el('ellipse', { class: 'pieza' }, R.disco);
    R.canto = el('path', { class: 'pieza' }, R.disco);
    R.caraDelante = el('ellipse', { class: 'pieza' }, R.disco);
    R.agujero = el('ellipse', { class: 'pieza-agujero' }, R.disco);
    R.marca = el('line', { class: 'pieza-etiqueta' }, R.disco);   // indicador del giro del eje 6
    R.mandril = crearEslabon(herr, 'kr-dedo', PIEZA.agujero - 2, PIEZA.agujero - 3);   // pasador que engancha en el agujero
    R.pinza = crearEslabon(herr, 'kr-pinza', 40, 34);
    R.brida = crearEslabon(herr, 'kr-brida', 28, 28);
    return R;
  }

  function suma(a, v, k) { return { x: a.x + v.x * k, y: a.y + v.y * k, z: a.z + v.z * k }; }
  function comb(a, b, ka, kb) { return { x: a.x * ka + b.x * kb, y: a.y * ka + b.y * kb, z: a.z * ka + b.z * kb }; }
  function punto(a, b) { return a.x * b.x + a.y * b.y + a.z * b.z; }

  // ---- cinemática: TCP (yaw, r, z) e inclinación de la muñeca -> ejes 2, 3 y muñeca.
  // inclina = 0: herramienta vertical hacia abajo (coger y dejar).
  // inclina = 90: herramienta horizontal hacia fuera; en la cámara, la cara de la pieza mira al objetivo.
  function cinematica(p) {
    var f = p.yaw * D2R, c = Math.cos(f), s = Math.sin(f);
    var b = (p.inclina || 0) * D2R, cb = Math.cos(b), sb = Math.sin(b);
    var t = { x: sb * c, y: sb * s, z: -cb };          // eje de la herramienta (muñeca -> pieza) = eje 6
    var u1 = { x: -s, y: c, z: 0 };                    // base del plano de la pieza (perpendicular a t)
    var u2 = { x: cb * c, y: cb * s, z: sb };
    var W0 = suma({ x: p.r * c, y: p.r * s, z: p.z }, t, -KR.herramienta);
    var r = Math.max(Math.hypot(W0.x, W0.y), 80) - KR.desfA2, h = W0.z - KR.zA2;
    var d = Math.hypot(r, h), dmax = KR.l1 + KR.l2 - 1;
    if (d > dmax) { r *= dmax / d; h *= dmax / d; d = dmax; }
    var a = Math.atan2(h, r) + Math.acos(limitar((KR.l1 * KR.l1 + d * d - KR.l2 * KR.l2) / (2 * KR.l1 * d), -1, 1));
    var r3 = KR.desfA2 + KR.l1 * Math.cos(a), z3 = KR.zA2 + KR.l1 * Math.sin(a);
    var rw = KR.desfA2 + r, W = { x: rw * c, y: rw * s, z: KR.zA2 + h };
    return {
      yaw: p.yaw, t: t, u1: u1, u2: u2,
      A2: { x: KR.desfA2 * c, y: KR.desfA2 * s, z: KR.zA2 },
      A3: { x: r3 * c, y: r3 * s, z: z3 },
      W: W,
      TCP: suma(W, t, KR.herramienta)
    };
  }

  // piezas sobre la cinta: la 0 está en el punto de recogida y las demás en cola detrás.
  // Mientras la cinta avanza, la 0 ya se la ha llevado el robot y la cola se desplaza un hueco.
  function pintarCinta(enPinza) {
    var ux = Math.cos(CINTA.ang * D2R), rp = PIEZA.diametro / 2;
    for (var i = 0; i < PIEZAS_CINTA; i++) {
      var pos = X_RECOGIDA - SENTIDO_CINTA * (i * PASO_CINTA - cinta.avance);
      var visible = i > 0 || (!cinta.activa && !enPinza);
      sup.cinta[i].setAttribute('cx', f1(pos));
      sup.cintaAgujero[i].setAttribute('cx', f1(pos));
      fro.cinta[i].setAttribute('x', f1(CINTA.cx + pos * ux - rp));
      sup.cinta[i].style.display = sup.cintaAgujero[i].style.display = fro.cinta[i].style.display = visible ? '' : 'none';
    }
    sup.marcas.setAttribute('transform', 'translate(' + f1(SENTIDO_CINTA * (cinta.avance % 60)) + ' 0)');
  }

  function proySup(p) { return [p.x, -p.y]; }
  function proyFro(p) { return [p.x, -p.z]; }
  var HACIA_OBS = { superior: { x: 0, y: 0, z: 1 }, frontal: { x: 0, y: -1, z: 0 } };   // hacia quien mira cada vista

  function ponerElipse(e, c, rx, ry, ang) {
    e.setAttribute('cx', f1(c[0])); e.setAttribute('cy', f1(c[1]));
    e.setAttribute('rx', f1(rx)); e.setAttribute('ry', f1(Math.max(ry, 0.5)));
    e.setAttribute('transform', 'rotate(' + ang.toFixed(2) + ' ' + f1(c[0]) + ' ' + f1(c[1]) + ')');
  }

  // pieza circular (cilindro de eje t) proyectada: dos caras elípticas unidas por el canto, con el
  // agujero central (pasante) en la cara visible y un indicador del giro del eje 6.
  function dibujarDisco(R, k, proy, obs, e) {
    var rp = PIEZA.diametro / 2, hp = PIEZA.alto / 2, t = k.t;
    var n2 = proy(t), ln = Math.hypot(n2[0], n2[1]);
    var m = ln > 1e-6 ? [-n2[1] / ln, n2[0] / ln] : [1, 0];          // eje mayor de la elipse
    var cos = punto(t, obs), menor = rp * Math.abs(cos);
    var ext = suma(k.TCP, t, hp), int = suma(k.TCP, t, -hp);
    var extVisible = cos > 0;
    var cDel = proy(extVisible ? ext : int), cAtr = proy(extVisible ? int : ext);
    var ang = Math.atan2(m[1], m[0]) / D2R;
    ponerElipse(R.caraAtras, cAtr, rp, menor, ang);
    ponerElipse(R.caraDelante, cDel, rp, menor, ang);
    R.canto.setAttribute('d', 'M' + f1(cAtr[0] + m[0] * rp) + ' ' + f1(cAtr[1] + m[1] * rp) +
      'L' + f1(cDel[0] + m[0] * rp) + ' ' + f1(cDel[1] + m[1] * rp) +
      'L' + f1(cDel[0] - m[0] * rp) + ' ' + f1(cDel[1] - m[1] * rp) +
      'L' + f1(cAtr[0] - m[0] * rp) + ' ' + f1(cAtr[1] - m[1] * rp) + 'Z');
    ponerElipse(R.agujero, cDel, PIEZA.agujero, PIEZA.agujero * Math.abs(cos), ang);
    var cara = extVisible ? ext : int;
    var m1 = proy(suma(cara, e, rp * 0.45)), m2 = proy(suma(cara, e, rp * 0.85));
    R.marca.setAttribute('x1', f1(m1[0])); R.marca.setAttribute('y1', f1(m1[1]));
    R.marca.setAttribute('x2', f1(m2[0])); R.marca.setAttribute('y2', f1(m2[1]));
    R.marca.style.display = Math.abs(cos) > 0.15 ? '' : 'none';   // de canto no se ve
  }

  function dibujarRobot(R, k, proy, giroEje6) {
    var a2 = proy(k.A2), a3 = proy(k.A3), w = proy(k.W);
    // carcasa del motor del eje 3/4, hacia atrás del antebrazo
    var dx = w[0] - a3[0], dy = w[1] - a3[1], n = Math.hypot(dx, dy) || 1;
    ponerEslabon(R.brazo, a2, a3);
    ponerEslabon(R.motor, a3, [a3[0] - dx / n * 70, a3[1] - dy / n * 70]);
    ponerEslabon(R.antebrazo, a3, w);
    centro(R.capA2, a2); centro(R.tapaA2, a2);
    centro(R.capA3, a3); centro(R.tapaA3, a3);
    centro(R.capA5, w);
    if (R.torreta) R.torreta.setAttribute('transform', 'rotate(' + (-k.yaw).toFixed(2) + ')');

    // brida, cuerpo de la pinza y pasador a lo largo del eje de la herramienta; la pieza gira con el eje 6
    var t = k.t, b1 = suma(k.W, t, 12), g = suma(k.W, t, 58);
    ponerEslabon(R.brida, w, proy(b1));
    ponerEslabon(R.pinza, proy(b1), proy(g));
    ponerEslabon(R.mandril, proy(g), proy(suma(k.TCP, t, PIEZA.alto / 2 - 3)));
    var a = giroEje6 * D2R;
    var marca = comb(k.u1, k.u2, -Math.sin(a), Math.cos(a));  // dirección del indicador de giro en la cara
    dibujarDisco(R, k, proy, HACIA_OBS[R.vista], marca);
  }

  // ---- animación (interpolación del TCP en coordenadas cilíndricas, con elevación)
  function cilindrica(p) { return { yaw: Math.atan2(p.y, p.x) / D2R, r: Math.hypot(p.x, p.y), z: p.z, inclina: p.inclina || 0 }; }
  var pose = cilindrica(EST.cinta), desde = pose, hacia = pose, t0 = 0, moviendo = false;
  var destinoNombre = 'cinta';
  var cinta = { activa: false, avance: 0, t0: 0 };   // avance de la cinta tras recoger una pieza

  function avanzarCinta() {
    if (!MOVIMIENTO) return;            // sin animación la cinta ya está en su sitio
    cinta.activa = true; cinta.avance = 0; cinta.t0 = performance.now();
    pedirFrame();
  }
  var pila = { buena: -1, mala: -1 };   // piezas que hay ahora en cada pila (dibujadas)
  var giro = 0, giroDesde = 0, giroHacia = 0, g0 = 0;
  var idFrame = 0;
  var vista = { estado: null };
  var primeraVez = true;

  function ponerDestino(nombre, saltar) {
    if (nombre === destinoNombre && !saltar) return;
    destinoNombre = nombre;
    desde = Object.assign({}, pose);
    hacia = cilindrica(destino(nombre, Math.max(0, pila[nombre] || 0)));
    if (saltar || !MOVIMIENTO) { pose = Object.assign({}, hacia); moviendo = false; }
    else { t0 = performance.now(); moviendo = true; }
    pedirFrame();
  }
  function ponerGiro(grados, saltar) {
    giroDesde = giro; giroHacia = grados;
    if (saltar || !MOVIMIENTO) giro = grados; else g0 = performance.now();
    pedirFrame();
  }
  function pedirFrame() { if (!idFrame) idFrame = requestAnimationFrame(frame); }

  function frame(ahora) {
    idFrame = 0;
    if (moviendo) {
      var t = limitar((ahora - t0) / MS_TRASLADO, 0, 1), e = suavizar(t);
      var dyaw = ((hacia.yaw - desde.yaw + 540) % 360) - 180;
      var arco = Math.sin(Math.PI * e);
      pose = {
        yaw: desde.yaw + dyaw * e,
        r: desde.r + (hacia.r - desde.r) * e - 40 * arco,
        z: desde.z + (hacia.z - desde.z) * e + ELEVACION * arco,
        inclina: desde.inclina + (hacia.inclina - desde.inclina) * e
      };
      if (t >= 1) { moviendo = false; pose = Object.assign({}, hacia); }
    }
    if (giro !== giroHacia) {
      var tg = limitar((ahora - g0) / MS_GIRO, 0, 1);
      giro = giroDesde + (giroHacia - giroDesde) * suavizar(tg);
      if (tg >= 1) giro = giroHacia;
    }
    if (cinta.activa) {
      var tc = limitar((ahora - cinta.t0) / MS_CINTA, 0, 1);
      cinta.avance = PASO_CINTA * suavizar(tc);
      if (tc >= 1) { cinta.activa = false; cinta.avance = 0; }   // las piezas ya ocupan el hueco siguiente
    }
    pintar();
    if (moviendo || giro !== giroHacia || cinta.activa) pedirFrame();
  }

  function pintar() {
    var k = cinematica(pose);
    // en el estado 0 la pinza va vacía a la cinta y allí coge la pieza que espera
    var conPieza = !(vista.estado === 0 && moviendo);
    var cls = 'pieza' + (vista.estado === 3 ? ' ok' : vista.estado === 4 ? ' nok' : '');
    [sup, fro].forEach(function (v) {
      v.robot.disco.style.display = conPieza ? '' : 'none';
      [v.robot.caraAtras, v.robot.canto, v.robot.caraDelante].forEach(function (e) { e.setAttribute('class', cls); });
    });
    pintarCinta(vista.estado === 0 && !moviendo);
    dibujarRobot(sup.robot, k, proySup, giro);
    dibujarRobot(fro.robot, k, proyFro, giro);
  }

  // ---- actualización con los datos del servidor
  var ultimaClaveEventos = '';

  function insignia(id, cls) { $(id).className = 'badge ' + cls; }

  // pilas: piezas apiladas una encima de otra. Mientras el robot lleva la pieza a la pila
  // (estado 3 o 4) el contador ya la incluye, pero aún no está apilada: se resta una.
  function dibujarPila(k, n) {
    var p = PILAS[k], cls = k === 'buena' ? 'ok' : 'nok', g = fro['pila_' + k];
    while (g.firstChild) g.removeChild(g.firstChild);
    for (var i = 0; i < Math.min(n, MAX_PILA); i++) {
      el('rect', { x: p.x - PIEZA.diametro / 2, y: -(Z_PILA + (i + 1) * PIEZA.alto), width: PIEZA.diametro,
        height: PIEZA.alto - 2, rx: 3, class: 'pieza en-pila ' + cls }, g);
    }
    sup['pila_' + k].style.display = sup['agujero_' + k].style.display = n > 0 ? '' : 'none';
    sup['cuenta_' + k].textContent = (k === 'buena' ? 'OK ' : 'NOK ') + n;
    fro['cuenta_' + k].textContent = (k === 'buena' ? 'OK ' : 'NOK ') + n;
  }
  function actualizarPilas(c, s) {
    var n = { buena: Math.max(0, c.buenas - (s === 3 ? 1 : 0)), mala: Math.max(0, c.malas - (s === 4 ? 1 : 0)) };
    ['buena', 'mala'].forEach(function (k) {
      if (n[k] !== pila[k]) { pila[k] = n[k]; dibujarPila(k, n[k]); }
    });
  }

  function actualizar(d) {
    $('celda').textContent = d.celda;
    $('robot').textContent = (d.robot || 'Robot') + ' · Inspección por visión';
    $('variable').textContent = d.variable;
    $('pOrigen').textContent = d.origen;
    $('pVariable').textContent = d.variable;
    $('pValor').textContent = d.valor_bruto === null ? '—' : d.valor_bruto;
    $('pPeriodo').textContent = d.periodo_ms + ' ms';
    $('pLectura').textContent = d.ms_lectura === null ? '—' : d.ms_lectura + ' ms';

    var im = $('insModo');
    im.textContent = d.modo === 'kvp' ? 'ROBOT REAL' : d.modo === 'escenario' ? 'ESCENARIO' : 'SIMULACIÓN';
    im.className = 'badge' + (d.modo === 'kvp' ? '' : ' sim');
    insignia('insWeb', 'good');
    insignia('insRobot', d.conectado ? 'good' : 'bad');

    var s = d.conectado ? d.estado : null;
    var sinDatos = s === null || s === undefined;

    var al = $('alarma');
    if (!d.conectado) { al.hidden = false; al.textContent = 'ENLACE CON EL ROBOT CAÍDO — ' + (d.ultimo_error || 'KukaVarProxy no responde'); }
    else if (sinDatos) { al.hidden = false; al.textContent = 'VALOR DE ESTADO NO VÁLIDO — ' + d.ultimo_error; }
    else al.hidden = true;

    // pilas antes que el destino: la altura de la pila decide dónde se deja la pieza
    actualizarPilas(d.contadores, s);

    // transiciones de estado -> destinos visuales
    if (!sinDatos && s !== vista.estado) {
      var primero = vista.estado === null;
      // el robot sale de la cinta con la pieza: la cinta avanza y trae la siguiente
      if (vista.estado === 0 && s !== 0) avanzarCinta();
      vista.estado = s;
      ponerDestino(POSE_DE_ESTADO[s], primero);
    }
    // ángulo de la pieza = giros del ciclo × 15° (lo cuenta el servidor: igual en todos los navegadores)
    if (!sinDatos && d.giros * PASO_GIRO !== giroHacia) ponerGiro(d.giros * PASO_GIRO, s === 0 || primeraVez);
    primeraVez = false;

    document.body.classList.toggle('nodata', sinDatos);
    [sup.camara, fro.camara].forEach(function (c) {
      c.classList.toggle('armed', !sinDatos && (s === 1 || s === 2));
      c.classList.toggle('flash', !sinDatos && ESTADOS_DESTELLO.indexOf(s) >= 0);
    });
    fro.textoCamara.textContent = (!sinDatos && (s === 1 || s === 2)) ? 'GIRO ' + (giroHacia % 360) + '°  ·  #' + d.giros : 'CÁMARA';
    if (sinDatos) pintar();

    // tarjeta de estado
    $('tarjetaEstado').className = 'panel state-card ' + (sinDatos ? 'nodata' : 's' + s);
    $('valorEstado').textContent = sinDatos ? '–' : s;
    $('nombreEstado').textContent = d.conectado ? d.nombre_estado : 'SIN DATOS';
    $('tiempoEstado').textContent = d.segundos_en_estado.toFixed(1) + ' s';
    $('numGiros').textContent = '×' + d.giros;
    var lis = $('pasos').children;
    for (var i = 0; i < lis.length; i++) lis[i].classList.toggle('active', !sinDatos && +lis[i].dataset.s === s);

    // indicadores
    var c = d.contadores, total = c.buenas + c.malas;
    $('kCiclos').textContent = c.ciclos;
    $('kBuenas').textContent = c.buenas;
    $('kMalas').textContent = c.malas;
    $('kRend').textContent = total ? (100 * c.buenas / total).toFixed(1) + ' %' : '– %';
    $('kUltimo').textContent = d.ultimo_ciclo_s ? d.ultimo_ciclo_s.toFixed(1) + ' s' : '– s';
    $('kActual').textContent = d.segundos_ciclo ? d.segundos_ciclo.toFixed(1) + ' s' : '– s';

    // eventos (solo se repintan si cambian)
    var clave = d.eventos.length ? d.eventos[0].t + '|' + d.eventos.length : '';
    if (clave !== ultimaClaveEventos) {
      ultimaClaveEventos = clave;
      $('eventos').innerHTML = d.eventos.map(function (e) {
        return '<li class="' + e.nivel + '"><time>' + hora(e.t) + '</time><span>' + escapar(e.texto) + '</span></li>';
      }).join('');
      $('numEventos').textContent = d.eventos.length + ' últimos';
    }
  }

  function sinEnlaceWeb() {
    insignia('insWeb', 'bad');
    insignia('insRobot', '');
    var al = $('alarma');
    al.hidden = false;
    al.textContent = 'SERVIDOR WEB NO DISPONIBLE — los datos no están actualizados';
    document.body.classList.add('nodata');
    [sup.camara, fro.camara].forEach(function (c) { c.classList.remove('armed', 'flash'); });
  }

  // ---- bucle de sondeo (nunca se solapa; límite de 1,5 s por petición)
  function sondear() {
    var ctl = window.AbortController ? new AbortController() : null;
    var tm = setTimeout(function () { if (ctl) ctl.abort(); }, 1500);
    fetch('/api/robot', { cache: 'no-store', signal: ctl ? ctl.signal : undefined })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(actualizar)
      .catch(sinEnlaceWeb)
      .then(function () { clearTimeout(tm); setTimeout(sondear, SONDEO_MS); });
  }

  // ---- resto de la interfaz
  function reloj() { $('reloj').textContent = new Date().toLocaleTimeString([], { hour12: false }); }

  function iniciarTema() {
    // ?tema=claro|oscuro en la URL fija el tema (útil en paneles de planta); si no, el último elegido
    var url = /[?&]tema=(claro|oscuro)/.exec(location.search);
    var guardado = url ? (url[1] === 'claro' ? 'light' : 'dark') : localStorage.getItem('tema-web');
    if (guardado) document.documentElement.dataset.theme = guardado;
    $('btnTema').addEventListener('click', function () {
      var t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = t;
      localStorage.setItem('tema-web', t);
    });
  }

  $('btnReiniciar').addEventListener('click', function () {
    if (confirm('¿Reiniciar los contadores de producción?')) fetch('/api/contadores/reiniciar', { method: 'POST' });
  });

  iniciarTema();
  crearSuperior();
  crearFrontal();
  pintar();
  reloj();
  setInterval(reloj, 1000);
  sondear();
})();
