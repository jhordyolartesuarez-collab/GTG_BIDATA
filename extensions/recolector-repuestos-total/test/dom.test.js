// Humo: las funciones inyectadas corren sin errores sobre un DOM sintético.
// NO prueban los selectores reales de AMS/togroup (eso es el modo diagnóstico en vivo).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'
import * as dom from '../lib/dom.js'

function montar(html) {
  const d = new JSDOM(`<body>${html}</body>`, { url: 'https://web.togroup.com/part?keywords=M1', pretendToBeVisual: true })
  const { window } = d
  Object.defineProperty(window.HTMLElement.prototype, 'offsetParent', { get() { return this.hidden ? null : this.parentNode } })
  Object.defineProperty(window.HTMLElement.prototype, 'innerText', { get() { return this.textContent } })
  return window
}
/** Ejecuta `f` con la ventana de jsdom como globales (como en la página real). */
function enPagina(window, f, ...args) {
  const previos = {}
  for (const k of ['document', 'window', 'HTMLInputElement', 'Event', 'getComputedStyle', 'location']) { previos[k] = globalThis[k]; Object.defineProperty(globalThis, k, { value: k === 'window' ? window : window[k], configurable: true, writable: true }) }
  try { return f(...args) } finally { for (const k of Object.keys(previos)) Object.defineProperty(globalThis, k, { value: previos[k], configurable: true, writable: true }) }
}

test('AMS: preparar, buscar y leer', () => {
  const w = montar(`
    <div class="ant-tabs-tab"><div class="ant-tabs-tab-btn">Part Infos</div></div>
    <input class="ant-input" id="q"><button>Search</button>
    <input class="ant-input" readonly value="AA048S00050"><input class="ant-input" readonly value="Stator">
    <input class="ant-input" readonly value="pcs"><input class="ant-input" readonly value="0.81"><input class="ant-input" readonly value="Yes">
    <div class="ant-table"><table><tbody class="ant-table-tbody"><tr class="ant-table-measure-row"><td></td></tr><tr><td>1</td><td>TWLC1256</td><td>Cortadora</td></tr></tbody></table></div>`)
  assert.equal(enPagina(w, dom.amsPreparar).ok, true)
  let busco = null
  w.document.querySelector('button').addEventListener('click', () => { busco = w.document.getElementById('q').value })
  assert.equal(enPagina(w, dom.amsBuscar, 'TWLC1256-SP-55').ok, true)
  assert.equal(busco, 'TWLC1256-SP-55')
  const l = enPagina(w, dom.amsLeer)
  assert.deepEqual(l.ro, ['AA048S00050', 'Stator', 'pcs', '0.81', 'Yes'])
  assert.deepEqual(l.filas, [['1', 'TWLC1256', 'Cortadora']])
  assert.equal(l.cargando, false)
  assert.equal(enPagina(w, dom.amsDiagnostico).pestanas[0], 'Part Infos')
})

test('AMS: errores explícitos cuando falta algo', () => {
  const w = montar('<p>login</p>')
  assert.equal(enPagina(w, dom.amsPreparar).error, 'AMS_SIN_PESTANA_PART_INFOS')
  assert.equal(enPagina(w, dom.amsBuscar, 'x').error, 'AMS_SIN_CAMPO_BUSQUEDA')
})

test('togroup: lista -> clic captura la URL, sin abrir pestaña', () => {
  const w = montar('<div class="res"><a><span>M1</span></a><span>Resultados para M1 texto largo</span></div>')
  assert.equal(enPagina(w, dom.tgInstalarGancho), true)
  const c = enPagina(w, dom.tgListaClic, 'M1')
  assert.equal(c.ok, true)
  w.document.querySelector('a').addEventListener('click', () => w.open('/part/abc123'))
  enPagina(w, dom.tgListaClic, 'M1')
  assert.equal(enPagina(w, dom.tgListaCaptura).cap, '/part/abc123')
})

test('togroup: dos resultados distintos = ambiguo, no elige; "contiene" no cuenta', () => {
  const w = montar('<a>M1</a><a>M1</a><a>M1-SP-55</a>')
  const r = enPagina(w, dom.tgListaClic, 'M1')
  assert.equal(r.ok, false); assert.equal(r.ambiguo, 2)
  const solo = montar('<a>M1-SP-55</a>')
  assert.equal(enPagina(solo, dom.tgListaClic, 'M1').ok, false) // nunca coincidencia parcial
})

test('togroup: estado de la lista (vacío / login) y gancho reversible', () => {
  const w = montar('<div class="ant-empty">Sin resultados</div>')
  assert.equal(enPagina(w, dom.tgListaEstado).vacio, true)
  const l = montar('<input type="password">')
  assert.equal(enPagina(l, dom.tgListaEstado).login, true)
  const original = w.open
  enPagina(w, dom.tgInstalarGancho)
  assert.notEqual(w.open, original)
  enPagina(w, dom.tgQuitarGancho)
  assert.equal(w.open, original)
})

test('togroup: dos filas con el mismo modelo = ambigua', () => {
  const w = montar('<div class="r-table-row"><span>M1</span><a>Compatible</a></div><div class="r-table-row"><span>M1</span><a>Compatible</a></div>')
  assert.equal(enPagina(w, dom.tgProductoFilas, 'M1').n, 2)
  assert.equal(enPagina(w, dom.tgProductoCompatibleClic, 'M1').error, 'TG_FILA_AMBIGUA')
})

test('diagnóstico no vuelca valores editables ni contraseñas', () => {
  const w = montar('<div class="ant-tabs-tab">Part Infos</div><input class="ant-input" value="secreto"><input type="password" value="clave">')
  const d = enPagina(w, dom.amsDiagnostico)
  assert.ok(!JSON.stringify(d).includes('secreto') && !JSON.stringify(d).includes('clave'))
})

test('togroup: sin resultado devuelve ok:false', () => {
  const w = montar('<p>nada</p>')
  assert.equal(enPagina(w, dom.tgListaClic, 'M1').ok, false)
})

test('togroup: producto -> buscar, fila, Compatible, modal', () => {
  const w = montar(`
    <input class="ant-input"><button>Buscar</button>
    <div class="r-table-row"><span>TWLC1256-SP-55</span><a>Compatible</a></div>
    <div class="r-table-row"><span>OTRO-SP-1</span><a>Compatible</a></div>
    <div class="ant-modal-body">Número de parte\nAA048S00050</div>`)
  assert.equal(enPagina(w, dom.tgProductoBuscar, 'TWLC1256-SP-55').ok, true)
  assert.deepEqual(enPagina(w, dom.tgProductoFilas, 'TWLC1256-SP-55'), { total: 2, hay: true, n: 1, cargando: false })
  assert.equal(enPagina(w, dom.tgProductoFilas, 'NOESTA').hay, false)
  let clics = 0
  w.document.querySelectorAll('.r-table-row a')[0].addEventListener('click', () => clics++)
  w.document.querySelectorAll('.r-table-row a')[1].addEventListener('click', () => clics += 10)
  assert.equal(enPagina(w, dom.tgProductoCompatibleClic, 'TWLC1256-SP-55').ok, true)
  assert.equal(clics, 1) // solo el enlace de SU fila
  assert.equal(enPagina(w, dom.tgProductoCompatibleClic, 'NOESTA').error, 'TG_FILA_NO_ENCONTRADA')
  assert.match(enPagina(w, dom.tgModalLeer).texto, /AA048S00050/)
  assert.ok(enPagina(w, dom.tgDiagnostico).filas.length === 2)
})

test('togroup: fila sin enlace Compatible', () => {
  const w = montar('<div class="r-table-row"><span>M1</span></div>')
  assert.equal(enPagina(w, dom.tgProductoCompatibleClic, 'M1').error, 'TG_SIN_ENLACE_COMPATIBLE')
})
