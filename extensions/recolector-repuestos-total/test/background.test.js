// Prueba la ORQUESTACIÓN (background.js) con un chrome.* simulado y tiempo virtual.
// No toca páginas reales: ejecutar() se responde según el nombre de la función inyectada.
import { test } from 'node:test'
import assert from 'node:assert/strict'

// Tiempo virtual: los temporizadores se ejecutan en orden de vencimiento cuando no queda
// trabajo pendiente (setImmediate real detecta que todo lo demás ya corrió).
let ahora = 0
const realSetImmediate = globalThis.setImmediate
let temporizadores = []
let bombeando = false
globalThis.Date.now = () => ahora
globalThis.setTimeout = (f, ms = 0) => {
  const t = { f, en: ahora + ms }
  temporizadores.push(t)
  if (!bombeando) { bombeando = true; realSetImmediate(bombear) }
  return t
}
globalThis.clearTimeout = (t) => { temporizadores = temporizadores.filter((x) => x !== t) }
function bombear() {
  if (temporizadores.length === 0) { bombeando = false; return }
  temporizadores.sort((a, b) => a.en - b.en)
  const t = temporizadores.shift()
  ahora = Math.max(ahora, t.en)
  t.f()
  realSetImmediate(bombear)
}

const MODAL_M1 = 'Número de parte\nNúmero de repuesto\nCódigo\nAA048S00050\nM1\nR2\nC1\nC2'
const MUNDO = {
  M1: { ams: { ro: ['AA048S00050', 'Stator', 'pcs', '0.81', 'Yes'], filas: [['1', 'C1', 'Cortadora']] }, tg: { esta: true, modal: MODAL_M1 } },
  M2: { ams: { ro: ['BB1', 'Tapa', 'set', '0', 'No'], filas: [['C9', 'Taladro']] }, tg: { esta: false } },
  M3: { ams: { ro: ['', '', '', '', ''], filas: [] }, tg: { esta: false } },
  M5: { ams: { ro: ['CC1', 'X', 'pcs', '1', 'No'], filas: [['C5', 'Eq']] }, tg: { esta: false, estado: { vacio: false } } },
  M6: { ams: { ro: ['DD1', 'X', 'pcs', '1', 'No'], filas: [['C6', 'Eq']] }, tg: { esta: false, estado: { login: true } } },
  M7: { ams: { ro: ['EE1', 'X', 'pcs', '1', 'No'], filas: [['C7', 'Eq']] }, tg: { esta: false, ambiguo: true } },
  M8: { ams: { ro: ['FF1', 'X', 'pcs', '250 g', 'No'], filas: [['C8', 'Eq']] }, tg: { esta: false } },
  M4: { ams: { ro: ['AA048S00050', 'Stator', 'pcs', '0.81', 'Yes'], filas: [['1', 'C1', 'Cortadora']] }, tg: { esta: true, modal: 'Número de parte\nNúmero de repuesto\nCódigo\nOTRA\nM4\nC1' } },
}
const s = { ams: { actual: { ro: ['', '', '', '', ''], filas: [] }, pendiente: null, carga: 0 }, tg: { modelo: null, clics: 0, cap: null, filas: 0, buscado: false } }
const urls = { 1: 'https://ams-de.totalbusiness.com/#/fitting/product/accessories/product', 2: 'https://web.togroup.com/part' }
const oyentes = new Set()
let onMensaje
const almacen = {}

globalThis.chrome = {
  storage: { local: { get: async (k) => ({ [k]: almacen[k] }), set: async (o) => { Object.assign(almacen, JSON.parse(JSON.stringify(o))) } } },
  runtime: { onMessage: { addListener: (f) => { onMensaje = f } }, sendMessage: async () => {} },
  tabs: {
    query: async ({ url }) => (url.includes('ams-de') ? [{ id: 1, url: urls[1] }] : [{ id: 2, url: urls[2] }]),
    get: async (id) => ({ id, url: urls[id] }),
    create: async () => ({ id: 9 }),
    update: async (id, { url }) => { urls[id] = url; if (id === 2) { s.tg = { modelo: decodeURIComponent((url.match(/keywords=([^&]+)/) || [])[1] || '') || s.tg.modelo, clics: 0, cap: null, filas: 0, buscado: false } } ; Promise.resolve().then(() => oyentes.forEach((f) => f(id, { status: 'complete' }))) },
    onUpdated: { addListener: (f) => oyentes.add(f), removeListener: (f) => oyentes.delete(f) },
  },
  scripting: {
    executeScript: async ({ func, args }) => [{ result: simular(func.name, args) }],
  },
}

function simular(nombre, args) {
  const m = args?.[0]
  switch (nombre) {
    case 'amsPreparar': return { ok: true }
    case 'amsBuscar': s.ams.pendiente = m; s.ams.carga = 2; return { ok: true }
    case 'amsLeer':
      if (s.ams.pendiente) {
        if (s.ams.carga > 0) { s.ams.carga--; return { ro: s.ams.actual.ro, cargando: true, filas: [] } }
        s.ams.actual = MUNDO[s.ams.pendiente].ams; s.ams.pendiente = null
      }
      return { ro: s.ams.actual.ro, cargando: false, filas: s.ams.actual.filas }
    case 'tgInstalarGancho': s.tg.gancho = true; return true
    case 'tgListaClic': {
      const t = MUNDO[s.tg.modelo]?.tg
      s.tg.clics++
      if (t?.ambiguo) return { ok: false, ambiguo: 2 }
      if (!t?.esta || s.tg.clics < 2) return { ok: false, n: 0 }
      s.tg.cap = '/part/HASH123'
      return { ok: true, exacto: true, href: null }
    }
    case 'tgListaEstado': return { cargando: false, login: false, vacio: true, ...(MUNDO[s.tg.modelo]?.tg.estado || {}) }
    case 'tgQuitarGancho': s.tg.gancho = false; return true
    case 'tgListaCaptura': return { cap: s.tg.cap, url: urls[2] }
    case 'tgProductoBuscar': s.tg.buscado = true; s.tg.filas = 0; return { ok: true }
    case 'tgProductoFilas': { s.tg.filas++; const t = MUNDO[s.tg.modelo]?.tg; return s.tg.filas < 2 ? { total: 5, hay: false, n: 0, cargando: true } : { total: 1, hay: !!t?.esta, n: t?.esta ? 1 : 0, cargando: false } }
    case 'tgProductoCompatibleClic': return { ok: true }
    case 'tgModalLeer': return { texto: MUNDO[s.tg.modelo].tg.modal }
    default: throw new Error('función inesperada ' + nombre)
  }
}

await import('../background.js')

function correr(texto) {
  return new Promise((resolver) => {
    onMensaje({ tipo: 'iniciar', texto }, null, () => {})
    const vigilar = () => {
      const e = almacen.estado
      if (e && !e.corriendo && e.total > 0 && e.hechos === e.total) return resolver(e)
      realSetImmediate(vigilar)
    }
    vigilar()
  })
}

test('recorre modelos: fila completa, modelo fuera de togroup, AMS sin datos, modal de otro repuesto', async () => {
  const e = await correr('M1\nM2\nM3\nM4\nM5\nM6\nM7\nM8')
  assert.equal(e.hechos, 8)
  const filas = e.filas.map((f) => f.split('\t'))
  assert.equal(filas.length, 2) // M1 y M2
  assert.deepEqual(filas[0].slice(0, 7), ['M1', '', 'AA048S00050', 'pcs', '0.81', 'Yes', 'C1;Cortadora'])
  assert.ok(filas[0][7].includes('AA048S00050|M1|R2|C1|C2'))
  assert.deepEqual(filas[1].slice(0, 7), ['M2', '', 'BB1', 'set', '0', 'No', 'C9;Taladro'])
  assert.equal(filas[1][7], '') // no está en togroup: compat vacío, no es error
  assert.ok(e.avisos.some((a) => a.modelo === 'M2' && /No está en togroup/.test(a.motivo)))
  const fallos = Object.fromEntries(e.fallos.map((f) => [f.modelo, f.motivo]))
  assert.match(fallos.M3, /AMS no encontró el repuesto/)
  assert.match(fallos.M4, /El modal es del repuesto OTRA/)
  // Sin evidencia de "sin resultados", o con login, o ambiguo: NO se entrega fila con compatibles vacíos.
  assert.match(fallos.M5, /revisá este modelo a mano/)
  assert.match(fallos.M6, /pide iniciar sesión/)
  assert.match(fallos.M7, /2 resultados distintos/)
  assert.match(fallos.M8, /Peso de AMS no reconocido/)
  assert.equal(s.tg.gancho, false) // el gancho de window.open siempre se deshace
})

test('lista con fórmula o vacía se rechaza sin arrancar', async () => {
  let resp
  onMensaje({ tipo: 'iniciar', texto: '=1+1\n\n' }, null, (r) => { resp = r })
  assert.equal(resp.ok, false)
})
