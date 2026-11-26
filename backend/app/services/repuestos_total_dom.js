// Funciones que `repuestos_total_recolector.py` INYECTA en AMS/togroup con
// Selenium (execute_script: el archivo entero sin los `export`, y se llama una
// por nombre). Cada una SOLO LEE la página o usa sus propios controles (escribir
// en el buscador, pulsar Search/Buscar/Compatible) -- nunca guarda, edita ni
// envía nada en AMS ni togroup. Los selectores vienen de la exploración manual
// del 2026-09-30 (antd en AMS; antd + ReactVirtualized en togroup); ante un
// fallo, el backend deja en el log el diagnóstico de la página para ajustarlos.

// ---------------------------------------------------------------- AMS
export function amsPreparar() {
  const visible = (e) => e.offsetParent !== null
  const tabs = [...document.querySelectorAll('.ant-tabs-tab')].filter(visible)
  // AMS muestra la interfaz en inglés o en español según el perfil.
  const tab = tabs.find((t) => /part\s*infos?|informaci[oó]n\s+de\s+repuestos/i.test(t.textContent || ''))
  if (!tab) return { ok: false, error: 'AMS_SIN_PESTANA_PART_INFOS', tabs: tabs.map((t) => (t.textContent || '').trim()).slice(0, 12) }
  if (!tab.classList.contains('ant-tabs-tab-active')) (tab.querySelector('.ant-tabs-tab-btn') || tab).click()
  return { ok: true }
}

// AMS pide cambiar la contraseña en cada inicio de sesión de esta cuenta (la misma de
// bot_togroup.py) y ese aviso tapa la página. Se cierra con Cancel: NUNCA con OK.
export function amsCerrarAvisoClave() {
  const w = [...document.querySelectorAll('.ant-modal-wrap')]
    .find((e) => getComputedStyle(e).display !== 'none' && /change password|cambiar contrase/i.test(e.innerText || ''))
  if (!w) return { cerrado: false }
  const cancelar = [...w.querySelectorAll('button')].find((b) => /^\s*(cancel|cancelar)\s*$/i.test(b.innerText || ''))
  if (!cancelar) return { cerrado: false, error: 'AMS_AVISO_CLAVE_SIN_CANCEL' }
  cancelar.click()
  return { cerrado: true }
}

export function amsBuscar(modelo) {
  const visible = (e) => e.offsetParent !== null
  // Nunca un campo de contraseña ni uno dentro de un aviso (el de cambiar contraseña de AMS tapaba la página).
  const editables = [...document.querySelectorAll('input.ant-input')]
    .filter((i) => !i.readOnly && visible(i) && i.type !== 'password' && !i.closest('.ant-modal-wrap'))
  const campo = editables[editables.length - 1]
  if (!campo) return { ok: false, error: 'AMS_SIN_CAMPO_BUSQUEDA' }
  const poner = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
  poner.call(campo, modelo)
  campo.dispatchEvent(new Event('input', { bubbles: true }))
  const botones = [...document.querySelectorAll('button')].filter(visible)
  const buscar = botones.find((b) => /^\s*(search|buscar)\s*$/i.test(b.textContent || '')) || botones.find((b) => /search|buscar/i.test(b.textContent || ''))
  if (!buscar) return { ok: false, error: 'AMS_SIN_BOTON_SEARCH', botones: botones.map((b) => (b.textContent || '').trim()).slice(0, 12) }
  // Clic DIFERIDO: en el mismo instante React aún no registró el valor y buscaría con el anterior.
  setTimeout(() => buscar.click(), 300)
  return { ok: true }
}

export function amsLeer() {
  const visible = (e) => e.offsetParent !== null
  const ro = [...document.querySelectorAll('input.ant-input')].filter((i) => i.readOnly && visible(i)).map((i) => i.value)
  const cargando = !!document.querySelector('.ant-spin-spinning')
  const filas = [...document.querySelectorAll('.ant-table-tbody tr')]
    .filter((tr) => visible(tr) && !tr.classList.contains('ant-table-placeholder') && !tr.classList.contains('ant-table-measure-row'))
    .map((tr) => [...tr.querySelectorAll('td')].map((td) => (td.innerText || '').trim()))
  return { ro, cargando, filas }
}

export function amsDiagnostico() {
  const visible = (e) => e.offsetParent !== null
  return {
    url: location.origin + location.pathname + location.hash.split('?')[0],
    pestanas: [...document.querySelectorAll('.ant-tabs-tab')].map((t) => (t.textContent || '').trim()),
    // Sin valores de campos editables ni de tipo password: el diagnóstico se pega en un chat.
    inputs: [...document.querySelectorAll('input')].filter(visible).map((i) => ({ clase: i.className.slice(0, 60), tipo: i.type, soloLectura: i.readOnly, valor: i.readOnly && i.type !== 'password' ? i.value.slice(0, 40) : undefined, ph: i.placeholder })),
    botones: [...document.querySelectorAll('button')].filter(visible).map((b) => (b.textContent || '').trim()).slice(0, 20),
    tablas: [...document.querySelectorAll('.ant-table')].filter(visible).map((t) => ({
      encabezados: [...t.querySelectorAll('thead th')].map((th) => (th.textContent || '').trim()),
      filas: [...t.querySelectorAll('tbody tr')].slice(0, 3).map((tr) => [...tr.querySelectorAll('td')].map((td) => (td.innerText || '').trim().slice(0, 40))),
    })),
  }
}

/** La misma consulta que hace «Part Infos» al buscar (solo lectura), con el token
 * de la sesión de ESTA pestaña (AMS lo guarda por pestaña). El token nunca sale. */
export async function amsApi(url) {
  let token = sessionStorage.getItem('ams_token')
  try {
    const v = JSON.parse(token)
    token = typeof v === 'string' ? v : v && (v.token || v.access_token || v.value)
  } catch (e) { /* el token sin comillas */ }
  if (!token) return { error: 'SIN_TOKEN' }
  try {
    const r = await fetch(url, { headers: { Authorization: token }, signal: AbortSignal.timeout(15000) })
    return r.ok ? { json: await r.json() } : { error: 'HTTP_' + r.status }
  } catch (e) {
    return { error: 'RED' }
  }
}

// ------------------------------------------------------------- togroup
/** Lista de resultados (/part?keywords=...): captura la URL que el resultado
 * abriría con window.open, en vez de abrir una pestaña nueva. Se deshace con
 * tgQuitarGancho (la pestaña es del usuario: no se le deja `window.open` cambiado). */
export function tgInstalarGancho() {
  if (!window.__gtgOpenOrig) window.__gtgOpenOrig = window.open
  window.__gtgCap = null
  window.open = function (url) { window.__gtgCap = String(url); return null }
  return true
}

export function tgQuitarGancho() {
  if (window.__gtgOpenOrig) { window.open = window.__gtgOpenOrig; window.__gtgOpenOrig = null }
  return true
}

/** Solo coincidencia EXACTA con el modelo (nunca "contiene"). Si hay más de un
 * resultado clicable distinto, devuelve ambiguo en vez de elegir uno. */
export function tgListaClic(modelo) {
  const visible = (e) => e.offsetParent !== null
  const buscado = modelo.trim().toLowerCase()
  const clicableDe = (hoja) => {
    let el = hoja
    for (let i = 0; i < 6 && el; i++, el = el.parentElement) {
      if (el.tagName === 'A' || el.getAttribute('role') === 'link' || getComputedStyle(el).cursor === 'pointer') return el
    }
    return hoja
  }
  const exactos = [...document.querySelectorAll('body *')].filter((e) => e.children.length === 0 && visible(e) && (e.textContent || '').trim().toLowerCase() === buscado)
  if (exactos.length === 0) return { ok: false, n: 0 }
  const clicables = [...new Set(exactos.map(clicableDe))]
  if (clicables.length > 1) return { ok: false, ambiguo: clicables.length }
  clicables[0].click()
  return { ok: true, href: clicables[0].getAttribute('href') }
}

export function tgListaCaptura() {
  return { cap: window.__gtgCap || null, url: location.origin + location.pathname }
}

/** Evidencia para distinguir "no está en togroup" de "la página no cargó / sesión vencida". */
export function tgListaEstado() {
  const cuerpo = document.body ? document.body.innerText || '' : ''
  return {
    cargando: !!document.querySelector('.ant-spin-spinning'),
    // Solo VISIBLES: AMS trae formularios de contraseña ocultos aun con sesión iniciada.
    login: [...document.querySelectorAll('input[type=password]')].some((i) => i.offsetParent !== null),
    vacio: !!document.querySelector('.ant-empty') || /no\s+(hay\s+)?(datos|resultados)|sin\s+resultados|no\s+(data|results)/i.test(cuerpo),
  }
}

/** Página del producto: escribe el modelo en su buscador y pulsa Buscar. */
export function tgProductoBuscar(modelo) {
  const visible = (e) => e.offsetParent !== null
  const boton = [...document.querySelectorAll('button')].filter(visible).find((b) => /^\s*buscar\s*$/i.test(b.textContent || ''))
  if (!boton) return { ok: false, error: 'TG_SIN_BOTON_BUSCAR' }
  // El buscador es el campo más cercano al botón Buscar. NUNCA uno dentro de una
  // fila de repuestos: esos son las cantidades de pedido (verificado en vivo 2026-09-30).
  const libre = (i) => !i.readOnly && visible(i) && !i.closest('.r-table-row')
  let campo = null
  for (let e = boton.parentElement; e && !campo; e = e.parentElement) {
    const cands = [...e.querySelectorAll('input.ant-input')].filter(libre)
    if (cands.length > 1) return { ok: false, error: 'TG_BUSCADOR_AMBIGUO' }
    campo = cands[0] || null
  }
  if (!campo) return { ok: false, error: 'TG_SIN_BUSCADOR' }
  const poner = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
  poner.call(campo, modelo)
  campo.dispatchEvent(new Event('input', { bubbles: true }))
  setTimeout(() => boton.click(), 300) // diferido: ver amsBuscar
  return { ok: true }
}

export function tgProductoFilas(modelo) {
  const buscado = modelo.trim().toLowerCase()
  const filas = [...document.querySelectorAll('.r-table-row')]
  const coinciden = filas.filter((r) => [...r.querySelectorAll('*')].some((e) => e.children.length === 0 && (e.textContent || '').trim().toLowerCase() === buscado))
  return { total: filas.length, hay: coinciden.length > 0, n: coinciden.length, cargando: !!document.querySelector('.ant-spin-spinning') }
}

export function tgProductoCompatibleClic(modelo) {
  const buscado = modelo.trim().toLowerCase()
  const filas = [...document.querySelectorAll('.r-table-row')]
  const coinciden = filas.filter((r) => [...r.querySelectorAll('*')].some((e) => e.children.length === 0 && (e.textContent || '').trim().toLowerCase() === buscado))
  if (coinciden.length === 0) return { ok: false, error: 'TG_FILA_NO_ENCONTRADA' }
  if (coinciden.length > 1) return { ok: false, error: 'TG_FILA_AMBIGUA' }
  const fila = coinciden[0]
  const enlace = [...fila.querySelectorAll('*')].find((e) => e.children.length === 0 && /^\s*compatible\s*$/i.test(e.textContent || ''))
  if (!enlace) return { ok: false, error: 'TG_SIN_ENLACE_COMPATIBLE' }
  enlace.click()
  return { ok: true }
}

export function tgModalLeer() {
  const modal = document.querySelector('.ant-modal-body')
  return modal ? { texto: modal.innerText || '' } : null
}

export function tgDiagnostico() {
  const visible = (e) => e.offsetParent !== null
  return {
    url: location.origin + location.pathname,
    inputs: [...document.querySelectorAll('input')].filter(visible).map((i) => ({ clase: i.className.slice(0, 60), tipo: i.type, soloLectura: i.readOnly, ph: i.placeholder })),
    botones: [...document.querySelectorAll('button')].filter(visible).map((b) => (b.textContent || '').trim()).slice(0, 20),
    filas: [...document.querySelectorAll('.r-table-row')].slice(0, 3).map((r) => (r.innerText || '').replace(/\s+/g, ' ').slice(0, 160)),
    modal: (document.querySelector('.ant-modal-body')?.innerText || '').slice(0, 300),
  }
}
