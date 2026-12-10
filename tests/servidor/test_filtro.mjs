// Filtro del historial de la web. Uso: node tests/servidor/test_filtro.mjs
import assert from 'node:assert';
import { pasaFiltro, resultado } from '../../src/server/web/util.js';

const ok = { pieza: 'a-001', clase: 0, clase_txt: 'OK', serie: '038105243', ts: '2026-12-10T15:39:44.123' };
const mala = { pieza: 'b-002', clase: 2, clase_txt: 'FALTA_01', serie: '', ts: '2026-12-09T08:00:00.000' };
const sinClase = { pieza: 'p1', clase: null, clase_txt: '', ts: '2026-12-09T09:00:00.000' };
const pasan = f => [ok, mala, sinClase].filter(p => pasaFiltro(p, f)).map(p => p.pieza).join(' ');

assert.equal(resultado(mala), 'Falta 01');
assert.equal(pasan({}), 'a-001 b-002 p1');
assert.equal(pasan({ r: 'OK' }), 'a-001');
assert.equal(pasan({ r: 'NOK' }), 'b-002 p1');
assert.equal(pasan({ r: 'Falta 01' }), 'b-002');
assert.equal(pasan({ dia: '2026-12-09' }), 'b-002 p1');
assert.equal(pasan({ q: '2026-12-10 15:' }), 'a-001');
assert.equal(pasan({ q: ' FALTA ' }), 'b-002');
assert.equal(pasan({ q: '0381', r: 'NOK' }), '');
console.log('test_filtro: OK');
