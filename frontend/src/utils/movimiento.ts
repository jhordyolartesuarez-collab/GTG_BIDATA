// El movimiento del sistema, nivel «Llamativa» (docs/GTG_BIDATA_MOTION_SYSTEM.md). Lo que CSS no alcanza:
// lo que se va, lo que cambia de sitio y el ✓ de lo guardado. Nada espera a una animación.

export type Animaciones = 'siempre' | 'sistema' | 'apagadas'
export const CLAVE_ANIMACIONES = 'gtg_bidata_animaciones'

/** «Siempre» de fábrica: el Windows de la oficina trae las animaciones apagadas y el sistema se veía sin ninguna. */
export function leerAnimaciones(): Animaciones {
  try {
    const guardado = localStorage.getItem(CLAVE_ANIMACIONES)
    if (guardado === 'sistema' || guardado === 'apagadas') return guardado
  } catch { /* sin localStorage: lo de fábrica */ }
  return 'siempre'
}

const pideMenos = () => typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

function aplicar() {
  const elegido = leerAnimaciones()
  const reducido = elegido === 'apagadas' || (elegido === 'sistema' && pideMenos())
  document.documentElement.dataset.movimiento = reducido ? 'reducido' : 'completo'
}

export function ponerAnimaciones(a: Animaciones) {
  try { localStorage.setItem(CLAVE_ANIMACIONES, a) } catch { /* dura hasta recargar */ }
  aplicar()
}

// Como el tema: se aplica al importar, antes de que React pinte nada.
if (typeof document !== 'undefined') {
  aplicar()
  if (typeof window.matchMedia === 'function') window.matchMedia('(prefers-reduced-motion: reduce)').addEventListener?.('change', aplicar)
}

export const movimientoReducido = () => document.documentElement.dataset.movimiento === 'reducido'
/** También falso donde no hay Web Animations (las pruebas): todo queda en su estado final de una vez. */
export const puedeMoverse = () => typeof Element.prototype.animate === 'function' && !movimientoReducido()

export const DURA = 640
export const SALE = 260
const PASO = 85
const FRENA = 'cubic-bezier(0, 0, 0, 1)'
const ESTANDAR = 'cubic-bezier(0.2, 0, 0, 1)'
const ACELERA = 'cubic-bezier(0.3, 0, 1, 1)'
/** El resorte de index.css (con su respaldo para navegadores sin `linear()`). */
const resorte = () => getComputedStyle(document.documentElement).getPropertyValue('--ease-resorte').trim() || ESTANDAR

export function animar(el: Element, cuadros: Keyframe[], ms = DURA, opciones: KeyframeAnimationOptions = {}): Animation | null {
  if (!puedeMoverse()) return null
  return el.animate(cuadros, { duration: ms, easing: resorte(), fill: 'backwards', ...opciones })
}

/** Entran una detrás de otra; de la octava en adelante, juntas. */
export function cascada(els: Element[]) {
  els.slice(0, 24).forEach((el, i) =>
    animar(el, [{ opacity: 0, transform: 'translateY(60px) scale(0.8)' }, {}], DURA, { delay: Math.min(i, 8) * PASO }))
}

// ---------- Lo último que se tocó ----------

let toque: { x: number; y: number; foto: HTMLElement | null; hora: number } | null = null
let boton: { el: HTMLElement; hora: number } | null = null

/** Se llama una vez, al arrancar. */
export function instalarMovimiento() {
  document.addEventListener('click', (e) => {
    const en = e.target instanceof Element ? e.target : null
    if (!en) return
    // Con Enter no hay punto: se usa el centro de lo enfocado.
    const r = en.getBoundingClientRect()
    const punto = e.clientX || e.clientY ? { x: e.clientX, y: e.clientY } : { x: r.x + r.width / 2, y: r.y + r.height / 2 }
    toque = { ...punto, foto: en instanceof HTMLImageElement ? en : (en.closest('button, a, li')?.querySelector('img') ?? null), hora: e.timeStamp }
    const b = en.closest<HTMLElement>('button')
    if (b) boton = { el: b, hora: e.timeStamp }
    const pestana = en.closest<HTMLElement>('[role="tab"], .chat-chips button')
    if (pestana) deslizarPestana(pestana)
  }, true)
}

/** La marca viaja de la pestaña que estaba elegida a la que se toca. */
function deslizarPestana(nueva: HTMLElement) {
  const lista = nueva.closest<HTMLElement>('[role="tablist"], .chat-chips')
  const vieja = lista?.querySelector<HTMLElement>('[aria-selected="true"], [aria-pressed="true"]')
  if (!lista || !vieja || vieja === nueva || !puedeMoverse()) return
  const de = vieja.getBoundingClientRect()
  const colorDe = getComputedStyle(vieja).backgroundColor
  const textoDe = getComputedStyle(nueva).color
  requestAnimationFrame(() => {
    if (!nueva.matches('[aria-selected="true"], [aria-pressed="true"]')) return
    const a = nueva.getBoundingClientRect()
    const caja = lista.getBoundingClientRect()
    const marca = document.createElement('span')
    marca.className = 'pestana-marca'
    Object.assign(marca.style, {
      left: `${a.left - caja.left + lista.scrollLeft}px`, top: `${a.top - caja.top}px`, width: `${a.width}px`, height: `${a.height}px`,
      background: colorDe, borderRadius: getComputedStyle(nueva).borderRadius,
    })
    lista.append(marca)
    const dx = de.left - a.left
    const dy = de.top - a.top
    const medio = `translate(${dx / 2}px, ${dy / 2}px) scaleX(${dy ? 1 : 1.45})`
    const viaje = animar(marca, [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: medio, offset: 0.45 }, { transform: 'none' }], DURA, { easing: 'cubic-bezier(0.3, 0, 0.2, 1)' })
    animar(nueva, [{ backgroundColor: 'transparent', color: textoDe }, { backgroundColor: 'transparent', color: textoDe, offset: 0.5 }, {}], DURA, { easing: 'linear' })
    terminar(viaje, () => marca.remove())
  })
}

function terminar(a: Animation | null, fin: () => void) {
  if (!a) { fin(); return }
  a.onfinish = fin
  a.oncancel = fin
}

// ---------- Lo que se va ----------

/** Lo que React acaba de quitar vuelve un momento, sin poder tocarse, para irse con movimiento.
 * Se llama desde la limpieza de un efecto de layout (todavía está en la página). */
export function alIrse(el: HTMLElement | null, pagina = false) {
  if (!el || !puedeMoverse() || 'quieto' in el.dataset || el.querySelector('video, canvas, iframe')) return
  const r = el.getBoundingClientRect()
  if (r.width === 0) return
  const ancestros: { n: HTMLElement; sigue: Node | null }[] = []
  for (let n: HTMLElement | null = el; n; n = n.parentElement) ancestros.push({ n, sigue: n.nextSibling })
  const caja = document.getElementById('contenido')?.getBoundingClientRect()
  // Al volver a entrar, el navegador pone todo arriba: se recuerda hasta dónde estaba corrido.
  const corridos = [el, ...el.querySelectorAll('*')].filter((x) => x.scrollTop || x.scrollLeft).map((x) => [x, x.scrollTop, x.scrollLeft] as const)
  queueMicrotask(() => {
    if (el.isConnected) return // StrictMode desmonta y vuelve a montar: no se fue
    const i = ancestros.findIndex(({ n }) => n.isConnected)
    if (i < 1) return
    const { n: quitado, sigue } = ancestros[i - 1]
    const padre = ancestros[i].n
    quitado.inert = true
    quitado.setAttribute('aria-hidden', 'true')
    quitado.style.pointerEvents = 'none'
    el.style.animation = 'none'
    // Un radio marcado que vuelve desmarcaría al de la pantalla nueva con el mismo nombre.
    quitado.querySelectorAll('input[type="radio"]').forEach((x) => x.removeAttribute('name'))
    let sobra: HTMLElement = quitado
    if (pagina) {
      if (!caja) return
      sobra = document.createElement('div')
      sobra.className = 'pagina-que-se-va'
      Object.assign(sobra.style, { left: `${caja.left}px`, width: `${caja.width}px` })
      Object.assign(el.style, { position: 'absolute', left: `${r.left - caja.left}px`, top: `${r.top}px`, width: `${r.width}px` })
      sobra.append(quitado)
      document.body.append(sobra)
    } else {
      if (el instanceof HTMLDialogElement) {
        el.setAttribute('open', '')
        Object.assign(el.style, {
          position: 'fixed', inset: 'auto', left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px`,
          margin: '0', maxWidth: 'none', maxHeight: 'none', zIndex: '60', transition: 'none',
        })
      }
      padre.insertBefore(quitado, sigue?.parentNode === padre ? sigue : null)
    }
    for (const [x, arriba, lado] of corridos) { x.scrollTop = arriba; x.scrollLeft = lado }
    const opciones: KeyframeAnimationOptions = { easing: ACELERA, fill: 'both' }
    const cuadros = pagina ? { opacity: 0, transform: `translateX(${-60 * sentido}px) scale(0.8)` } : salidaDe(el, r)
    terminar(animar(el, [{}, cuadros], pagina ? DURA / 2 : SALE, opciones), () => sobra.remove())
    if (quitado !== el) animar(quitado, [{}, { opacity: 0 }], SALE, opciones)
  })
}

function salidaDe(el: HTMLElement, r: DOMRect): Keyframe {
  if (el.classList.contains('drawer-enter')) return { transform: 'translateX(-105%)' }
  if (el.classList.contains('dropdown-enter')) return { opacity: 0, transform: 'scale(0.8)' }
  if (r.width > innerWidth * 0.95 && r.height > innerHeight * 0.95) return { opacity: 0 }
  if (el.matches('aside')) return { transform: 'translateX(105%)' } // panel de la derecha
  if (r.bottom >= innerHeight - 2) return { transform: 'translateY(105%)' } // hoja pegada abajo
  return { opacity: 0, transform: 'translateY(60px) scale(0.8)' }
}

// ---------- Cambio de pantalla ----------

/** 1: se avanza; -1: se vuelve. */
let sentido = 1
let antes = { ruta: '', idx: 0 }
/** La grilla y la ficha no se mueven (son para leer) y lo fijo del chat del celular se correría. */
const quieta = (ruta: string) => /^\/(productos-grilla|productos\/nuevo-desde-zk|agregar|hibrido|ficha)/.test(ruta)
  || (innerWidth < 768 && /^\/(chats|administracion\/conciliacion)/.test(ruta))

const enHistorial = () => Number((history.state as { idx?: number } | null)?.idx ?? 0)

/** Mira hacia dónde se va ANTES de que se vaya la pantalla anterior (se llama al pintar la nueva). */
export function anotarRuta(ruta: string) {
  if (ruta === antes.ruta) return
  const idx = enHistorial()
  sentido = idx < antes.idx || antes.ruta.startsWith(`${ruta === '/' ? '' : ruta}/`) ? -1 : 1
  antes = { ruta, idx }
  dentro = { ruta: '', idx }
}

export function entrarPagina(el: HTMLElement, ruta: string) {
  const marco = document.getElementById('contenido') ?? el.parentElement
  if (!marco || quieta(ruta)) return
  const a = animar(el, [{ transform: `translateX(${100 * sentido}%) scale(0.9)` }, {}], DURA, { easing: ESTANDAR })
  if (!a) return
  marco.style.overflowX = 'clip' // que deslizarse no abra la barra horizontal
  terminar(a, () => { marco.style.overflowX = '' })
}

/** La última pantalla interna (PantallaInterna); vacía al cambiar de dirección. */
let dentro = { ruta: '', idx: 0 }
let entran: HTMLElement[] = []
/** La pantalla de afuera ya se está moviendo: lo de adentro va con ella. */
const afueraSeMueve = (el: HTMLElement) => puedeMoverse() && (el.parentElement?.closest('.page-enter')?.getAnimations().length ?? 0) > 0

export function entrarDentro(el: HTMLElement, ruta: string) {
  const de = dentro
  dentro = { ruta, idx: enHistorial() }
  if (de.ruta !== ruta) sentido = dentro.idx < de.idx || de.ruta.startsWith(`${ruta}/`) ? -1 : 1
  entran.push(el)
  if (entran.length > 1) return
  // Después de los efectos de toda la pintada: si hay una dentro de otra, se mueve solo la de afuera.
  queueMicrotask(() => {
    const juntas = entran
    entran = []
    if (!de.ruta || de.ruta === ruta) return // recién se llegó a la página
    for (const e of juntas) if (!juntas.some((otra) => otra !== e && otra.contains(e)) && !afueraSeMueve(e)) entrarPagina(e, ruta)
  })
}

export function irseDentro(el: HTMLElement) {
  if (!afueraSeMueve(el)) alIrse(el, true)
}

// ---------- Guardado ----------

/** El botón que se acaba de tocar, si fue ahora mismo: es el que pidió guardar. */
export function botonRecienTocado(): { el: HTMLElement; r: DOMRect } | null {
  if (!boton || performance.now() - boton.hora > 1500 || !boton.el.isConnected) return null
  return { el: boton.el, r: boton.el.getBoundingClientRect() }
}

/** ✓ sobre el botón que guardó, con chispas doradas. Solo se llama con el guardado ya confirmado. */
export function celebrar(b: { el: HTMLElement; r: DOMRect } | null) {
  if (!b || !puedeMoverse()) return
  const r = b.el.isConnected ? b.el.getBoundingClientRect() : b.r
  if (r.width === 0) return
  const visto = document.createElement('div')
  visto.className = 'visto-bueno'
  visto.setAttribute('aria-hidden', 'true')
  visto.innerHTML = '<svg viewBox="0 0 24 24"><path d="M4 12.5l5.2 5.2L20 7" pathLength="1" stroke-dasharray="1"/></svg>'
  if (r.width > 110) visto.append('Listo')
  Object.assign(visto.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px`, borderRadius: getComputedStyle(b.el).borderRadius || '10px' })
  document.body.append(visto)
  // Por encima también de una ventana abierta (<dialog>).
  if (typeof visto.showPopover === 'function') { visto.popover = 'manual'; visto.showPopover() }
  animar(visto, [{ transform: 'scale(0.8)', opacity: 0 }, {}])
  animar(visto.querySelector('path')!, [{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], DURA * 0.8, { easing: ESTANDAR, delay: 90 })
  for (let i = 0; i < 12; i++) {
    const chispa = document.createElement('i')
    const angulo = (i / 12) * Math.PI * 2
    visto.append(chispa)
    animar(chispa, [
      { transform: 'translate(-50%, -50%)', opacity: 1 },
      { transform: `translate(${Math.cos(angulo) * 105}px, ${Math.sin(angulo) * 60}px) scale(0.2)`, opacity: 0 },
    ], 900, { easing: FRENA, fill: 'both' })
  }
  // Si el botón ya no está (su ventana se cerró), el ✓ se va antes: no queda flotando sobre lo demás.
  setTimeout(() => terminar(
    animar(visto, [{ opacity: 1 }, { opacity: 0 }], SALE, { delay: b.el.isConnected ? 700 : 0, easing: ACELERA, fill: 'forwards' }),
    () => visto.remove(),
  ), 600)
}

// ---------- Campana, fotos y tema ----------

export function sacudir(icono: Element | null, numero: Element | null) {
  if (icono) animar(icono, [0, 26, -21, 14, -8, 0].map((g) => ({ transform: `rotate(${g}deg)` })), DURA * 1.7, { easing: 'ease-in-out' })
  if (numero) animar(numero, [{ transform: 'scale(0)' }, { transform: 'scale(1.5)', offset: 0.5 }, {}], DURA, { easing: ESTANDAR })
}

const desdeHasta = (de: DOMRect, a: DOMRect) =>
  `translate(${de.x + de.width / 2 - a.x - a.width / 2}px, ${de.y + de.height / 2 - a.y - a.height / 2}px) scale(${Math.max(de.width / a.width, 0.05)})`

/** La foto crece desde la miniatura que se tocó. Devuelve cómo despedirla: vuelve a su miniatura. */
export function crecerFoto(area: HTMLElement, fondo: HTMLElement): () => void {
  const mini = toque && performance.now() - toque.hora < 1500 ? toque.foto : null
  const donde = () => (mini?.isConnected ? mini.getBoundingClientRect() : null)
  const de = donde()
  animar(fondo, [{ opacity: 0 }, {}], SALE, { easing: ESTANDAR })
  if (de?.width) animar(area, [{ transform: desdeHasta(de, area.getBoundingClientRect()) }, {}], 700)
  return () => {
    const a = donde()
    const padre = fondo.parentElement
    if (!padre || !puedeMoverse()) return
    const desde = area.getBoundingClientRect()
    queueMicrotask(() => {
      if (fondo.isConnected || !padre.isConnected) return
      fondo.inert = true
      fondo.style.pointerEvents = 'none'
      padre.append(fondo)
      if (a?.width) animar(area, [{}, { transform: desdeHasta(a, desde) }], 340, { easing: ESTANDAR, fill: 'both' })
      terminar(animar(fondo, [{}, { opacity: 1, offset: 0.6 }, { opacity: 0 }], 340, { easing: 'linear', fill: 'both' }), () => fondo.remove())
    })
  }
}

/** El tema nuevo se abre como un círculo desde donde se tocó. `cambiar` debe dejar el tema puesto al volver. */
export function abrirEnCirculo(cambiar: () => void) {
  if (typeof document.startViewTransition !== 'function' || !puedeMoverse()) { cambiar(); return }
  const x = toque?.x ?? innerWidth / 2
  const y = toque?.y ?? innerHeight / 2
  const radio = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))
  const t = document.startViewTransition(cambiar)
  t.ready.then(() => document.documentElement.animate(
    [{ clipPath: `circle(0px at ${x}px ${y}px)` }, { clipPath: `circle(${radio}px at ${x}px ${y}px)` }],
    { duration: DURA * 1.2, easing: ESTANDAR, pseudoElement: '::view-transition-new(root)' },
  ), () => undefined)
}
