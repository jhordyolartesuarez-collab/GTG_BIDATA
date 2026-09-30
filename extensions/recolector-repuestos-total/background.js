// Service worker: recorre la lista de modelos, uno por vez, y por cada uno
//   1) consulta AMS (pestaña ya abierta del usuario, con su sesión),
//   2) consulta togroup (otra pestaña),
//   3) arma la fila para FICHAS TOGROUP > Repuestos TOTAL.
// Una sola pestaña por página (se reutiliza la que ya tenga abierta el usuario).
// Solo lee; el polling vive aquí (no en la página) para que una pestaña en segundo
// plano no frene los temporizadores.
import { construirFilaTsv, dividirModelos, elegirEquipo, interpretarCamposAms, modalAPipes, validarModal } from './lib/parse.js'
import * as dom from './lib/dom.js'

const AMS_URL = 'https://ams-de.totalbusiness.com/#/fitting/product/accessories/product'
const AMS_PATRON = 'https://ams-de.totalbusiness.com/*'
const TG_PATRON = 'https://web.togroup.com/*'
const tgListaUrl = (modelo) => `https://web.togroup.com/part?keywords=${encodeURIComponent(modelo)}`

const dormir = (ms) => new Promise((r) => setTimeout(r, ms))

let estado = { corriendo: false, parar: false, total: 0, hechos: 0, actual: '', filas: [], fallos: [], avisos: [] }
const guardar = () => chrome.storage.local.set({ estado })
// Si el navegador durmió la extensión a mitad de una recolección, no dejar el estado "corriendo".
const recuperado = chrome.storage.local.get('estado').then(({ estado: previo }) => {
  if (previo && !estado.corriendo && estado.total === 0) {
    estado = { ...previo }
    if (previo.corriendo) {
      estado = { ...previo, corriendo: false, parar: false, actual: '' }
      estado.fallos = [...(previo.fallos || []), { modelo: '(sistema)', motivo: 'La recolección se interrumpió; las filas ya recolectadas se conservan.' }]
      guardar()
    }
  }
})
const emitir = () => { guardar(); chrome.runtime.sendMessage({ tipo: 'estado', estado }).catch(() => {}) }

class Fallo extends Error {}

async function ejecutar(tabId, func, args = []) {
  const [r] = await chrome.scripting.executeScript({ target: { tabId }, world: 'MAIN', func, args })
  return r?.result
}

async function esperar(fn, pred, { timeout = 15000, intervalo = 300, motivo }) {
  const limite = Date.now() + timeout
  let ultimo
  while (Date.now() < limite) {
    if (estado.parar) throw new Fallo('Detenido por el usuario.')
    try { ultimo = await fn() } catch (e) { ultimo = undefined }
    if (ultimo !== undefined && pred(ultimo)) return ultimo
    await dormir(intervalo)
  }
  throw new Fallo(motivo)
}

const sinHash = (u) => String(u).split('#')[0]

async function navegar(tabId, url) {
  const actual = (await chrome.tabs.get(tabId)).url || ''
  // Cambiar solo el #hash es navegación dentro del mismo documento: no emite "complete".
  if (sinHash(actual) === sinHash(url) && actual !== url) {
    await chrome.tabs.update(tabId, { url }).catch(() => { throw new Fallo('No se pudo navegar (¿se cerró la pestaña?).') })
    await dormir(1500)
    return
  }
  await new Promise((resolve, reject) => {
    const limite = setTimeout(() => { chrome.tabs.onUpdated.removeListener(oyente); reject(new Fallo('La página tardó demasiado en cargar.')) }, 30000)
    const oyente = (id, info) => {
      if (id === tabId && info.status === 'complete') { clearTimeout(limite); chrome.tabs.onUpdated.removeListener(oyente); resolve() }
    }
    chrome.tabs.onUpdated.addListener(oyente)
    chrome.tabs.update(tabId, { url }).catch(() => {
      clearTimeout(limite); chrome.tabs.onUpdated.removeListener(oyente)
      reject(new Fallo('No se pudo navegar (¿se cerró la pestaña?).'))
    })
  })
  await dormir(600)
}

async function tabDe(patron, urlInicial) {
  const [existente] = await chrome.tabs.query({ url: patron })
  if (existente) return existente.id
  const nueva = await chrome.tabs.create({ url: urlInicial, active: false })
  await navegar(nueva.id, urlInicial)
  return nueva.id
}

// ------------------------------------------------------------------ AMS
async function consultarAms(tabId, modelo) {
  const tab = await chrome.tabs.get(tabId)
  if (!tab.url?.includes('#/fitting/product/accessories/product')) await navegar(tabId, AMS_URL)
  const prep = await esperar(
    () => ejecutar(tabId, dom.amsPreparar), (r) => r.ok,
    { timeout: 12000, motivo: 'AMS: no aparece la pestaña «Part Infos» (¿sesión iniciada en AMS?).' },
  )
  if (!prep.ok) throw new Fallo(`AMS: ${prep.error}`)
  await dormir(400)
  const antes = (await ejecutar(tabId, dom.amsLeer)).ro[0] ?? ''
  const b = await ejecutar(tabId, dom.amsBuscar, [modelo])
  if (!b.ok) throw new Fallo(`AMS: ${b.error}`)
  // Los campos de solo lectura conservan el repuesto anterior hasta que llega el
  // nuevo: solo se acepta una lectura tras ver cargar (spinner) o tras un cambio.
  let vioCarga = false
  const lectura = await esperar(
    () => ejecutar(tabId, dom.amsLeer),
    (r) => {
      if (r.cargando) { vioCarga = true; return false }
      return r.ro.length >= 5 && (vioCarga || r.ro[0] !== antes)
    },
    { timeout: 12000, motivo: 'AMS no devolvió datos nuevos (repuesto inexistente, o igual al anterior).' },
  )
  const campos = interpretarCamposAms(lectura.ro)
  if (!campos.ok) throw new Fallo(campos.motivo)
  const equipo = elegirEquipo(lectura.filas)
  if (!equipo) throw new Fallo('AMS no mostró productos aplicables para este repuesto.')
  return { ...campos.ams, equipo, productos: lectura.filas.length }
}

// -------------------------------------------------------------- togroup
const AUSENTE = (motivo) => ({ compat: '', aviso: `No está en togroup (${motivo}).` })

/** "No está en togroup" solo se concluye con EVIDENCIA positiva (aviso explícito de
 * "sin resultados", o una lista que cargó y no trae el modelo). Cualquier otra
 * duda (sesión vencida, página que no cargó, selector que no calza) es Fallo: la
 * fila NO se entrega con compatibles vacíos por error. */
async function consultarTogroup(tabId, modelo, numeroParte) {
  await navegar(tabId, tgListaUrl(modelo))
  await ejecutar(tabId, dom.tgInstalarGancho)
  try {
    return await flujoTogroup(tabId, modelo, numeroParte)
  } finally {
    await ejecutar(tabId, dom.tgQuitarGancho).catch(() => {})
  }
}

async function flujoTogroup(tabId, modelo, numeroParte) {
  const urlLista = sinHash((await chrome.tabs.get(tabId)).url)
  // 1) Lista de resultados: UN solo clic efectivo sobre el resultado exacto.
  const limite = Date.now() + 20000
  let clic = null
  while (Date.now() < limite) {
    if (estado.parar) throw new Fallo('Detenido por el usuario.')
    const r = await ejecutar(tabId, dom.tgListaClic, [modelo]).catch(() => null)
    if (r?.ambiguo) throw new Fallo(`togroup: ${r.ambiguo} resultados distintos coinciden con el modelo; revisalo a mano.`)
    if (r?.ok) { clic = r; break }
    await dormir(400)
  }
  if (!clic) {
    const est = await ejecutar(tabId, dom.tgListaEstado).catch(() => null)
    if (!est) throw new Fallo('togroup: no se pudo leer la página (¿sesión vencida?).')
    if (est.login) throw new Fallo('togroup: pide iniciar sesión.')
    if (!est.cargando && est.vacio) return AUSENTE('la búsqueda no devolvió resultados')
    throw new Fallo('togroup no mostró el resultado ni un aviso de «sin resultados»; revisá este modelo a mano.')
  }
  let destino = null
  const fin = Date.now() + 6000
  while (!destino && Date.now() < fin) {
    const r = await ejecutar(tabId, dom.tgListaCaptura).catch(() => null)
    if (r?.cap) destino = new URL(r.cap, 'https://web.togroup.com').toString()
    else if (r && r.url !== urlLista && /\/part\/[^/?#]+/.test(r.url)) destino = r.url
    else await dormir(250)
  }
  if (!destino) throw new Fallo('togroup no abrió la página del producto al pulsar el resultado.')
  if (!destino.startsWith('https://web.togroup.com/part/')) throw new Fallo('togroup devolvió una dirección inesperada.')
  if (sinHash(destino) !== sinHash((await chrome.tabs.get(tabId)).url)) await navegar(tabId, destino)
  await dormir(500)
  // 2) Página del producto: filtrar por el modelo y abrir «Compatible» de SU fila.
  const b = await esperar(() => ejecutar(tabId, dom.tgProductoBuscar, [modelo]), (r) => r.ok, { timeout: 12000, motivo: 'togroup: no aparece el buscador del producto.' })
  if (!b.ok) throw new Fallo(`togroup: ${b.error}`)
  let vioCarga = false
  let filas = null
  const fin2 = Date.now() + 12000
  while (Date.now() < fin2) {
    if (estado.parar) throw new Fallo('Detenido por el usuario.')
    const r = await ejecutar(tabId, dom.tgProductoFilas, [modelo]).catch(() => null)
    if (r?.cargando) vioCarga = true
    else if (r && (r.hay || (vioCarga && r.total > 0))) { filas = r; break }
    await dormir(300)
  }
  if (!filas) {
    const est = await ejecutar(tabId, dom.tgListaEstado).catch(() => null)
    const r = await ejecutar(tabId, dom.tgProductoFilas, [modelo]).catch(() => null)
    if (est?.login) throw new Fallo('togroup: pide iniciar sesión.')
    if (r && r.total === 0 && est && !est.cargando && est.vacio) return AUSENTE('la lista de partes está vacía')
    throw new Fallo('togroup: la lista de partes no cargó; revisá este modelo a mano.')
  }
  if (!filas.hay) return AUSENTE('la lista de partes cargó y no trae el modelo')
  if (filas.n > 1) throw new Fallo(`togroup: ${filas.n} filas coinciden con el modelo; revisalo a mano.`)
  const c = await ejecutar(tabId, dom.tgProductoCompatibleClic, [modelo])
  if (!c.ok) {
    if (c.error === 'TG_SIN_ENLACE_COMPATIBLE') return { compat: '', aviso: 'togroup no muestra «Compatible» para este repuesto.' }
    throw new Fallo(`togroup: ${c.error}`)
  }
  // 3) Modal: se acepta cuando el texto quedó igual en dos lecturas seguidas.
  let previo = null
  let texto = null
  const fin3 = Date.now() + 10000
  while (Date.now() < fin3) {
    if (estado.parar) throw new Fallo('Detenido por el usuario.')
    const m = await ejecutar(tabId, dom.tgModalLeer).catch(() => null)
    const t = m?.texto?.trim() || ''
    if (t && t === previo) { texto = t; break }
    previo = t || null
    await dormir(400)
  }
  if (!texto) throw new Fallo('togroup: el modal de compatibles no se abrió o no se estabilizó.')
  const pipes = modalAPipes(texto)
  const v = validarModal(pipes, numeroParte)
  if (!v.ok) throw new Fallo(`togroup: ${v.motivo}`)
  return { compat: pipes, aviso: null }
}

// ------------------------------------------------------------ orquestación
async function correr(modelos) {
  estado = { corriendo: true, parar: false, total: modelos.length, hechos: 0, actual: '', filas: [], fallos: [], avisos: [] }
  emitir()
  let amsTab, tgTab
  try {
    amsTab = await tabDe(AMS_PATRON, AMS_URL)
    tgTab = await tabDe(TG_PATRON, 'https://web.togroup.com/part')
  } catch (e) {
    estado.fallos.push({ modelo: '(inicio)', motivo: e.message || 'No se pudieron abrir AMS/togroup.' })
    estado.corriendo = false
    return emitir()
  }
  for (const modelo of modelos) {
    if (estado.parar) break
    estado.actual = modelo
    emitir()
    try {
      const ams = await consultarAms(amsTab, modelo)
      const tg = await consultarTogroup(tgTab, modelo, ams.numeroParte)
      estado.filas.push(construirFilaTsv({ modelo, ams, compat: tg.compat }))
      if (tg.aviso) estado.avisos.push({ modelo, motivo: tg.aviso })
      if (ams.productos > 1) estado.avisos.push({ modelo, motivo: `AMS lista ${ams.productos} productos aplicables; se usó el primero (${ams.equipo.codigo}).` })
    } catch (e) {
      estado.fallos.push({ modelo, motivo: e instanceof Fallo || e instanceof Error ? e.message : 'Error inesperado.' })
    }
    estado.hechos += 1
    emitir()
  }
  estado.corriendo = false
  estado.actual = ''
  emitir()
}

async function diagnostico() {
  const salida = {}
  const [ams] = await chrome.tabs.query({ url: AMS_PATRON })
  const [tg] = await chrome.tabs.query({ url: TG_PATRON })
  if (ams) salida.ams = await ejecutar(ams.id, dom.amsDiagnostico).catch((e) => ({ error: String(e) }))
  if (tg) salida.togroup = await ejecutar(tg.id, dom.tgDiagnostico).catch((e) => ({ error: String(e) }))
  return salida
}

chrome.runtime.onMessage.addListener((msg, _emisor, responder) => {
  if (msg?.tipo === 'iniciar') {
    if (estado.corriendo) return responder({ ok: false, motivo: 'Ya hay una recolección en curso.' })
    const { modelos, rechazados } = dividirModelos(msg.texto)
    if (modelos.length === 0) return responder({ ok: false, motivo: 'No hay modelos válidos.', rechazados })
    correr(modelos)
    responder({ ok: true, total: modelos.length, rechazados })
  } else if (msg?.tipo === 'parar') {
    estado.parar = true
    responder({ ok: true })
  } else if (msg?.tipo === 'estado') {
    recuperado.then(() => responder({ estado }))
    return true
  } else if (msg?.tipo === 'diagnostico') {
    diagnostico().then((d) => responder({ ok: true, diagnostico: d })).catch(() => responder({ ok: false, diagnostico: {} }))
    return true
  }
  return false
})
