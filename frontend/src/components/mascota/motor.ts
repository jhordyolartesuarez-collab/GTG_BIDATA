/** Motor de la mascota (docs/MASCOTA.md): física, animación y comportamiento.
 *
 * Reglas que este archivo no rompe nunca:
 * - Solo LEE la página: no hace clic, no escribe en campos, no llama a la API.
 * - La capa entera tiene `pointer-events: none`; solo el cuerpo y el globo
 *   reciben toques. Si pasas apurado junto a ella, se aparta.
 * - Ante un diálogo, la cámara, un visor o el menú móvil, se esconde.
 * - Cualquier excepción interna la apaga en silencio: nunca rompe la app.
 * Se mueve con DOM directo (no con estado de React) para no re-renderizar la
 * app 60 veces por segundo. */
import { LAPTOP, PERSONAJES, TENTACULOS, trazoBoca, trazoCejas, type Expresion, type Personaje, type PersonajeId } from './personajes'
import type { Gravedad, Hallazgo } from './hallazgos'
import type { AccionClaude } from '../../api/mascotaClaude'
import { buscarElemento } from './pantalla'

export interface ElementosMascota {
  mascota: HTMLDivElement
  raiz: SVGGElement
  sombra: SVGEllipseElement
  globo: HTMLDivElement
  insignia: HTMLDivElement
}

export interface OpcionesMascota {
  personaje: PersonajeId
  reducirMovimiento: boolean
  recolectar: () => Hallazgo[]
  alElegirPersonaje: (id: PersonajeId) => void
  alOcultar: () => void
  /** Navega dentro de la app; solo se llama cuando el usuario toca "Llévame a corregirlo". */
  navegar: (ruta: string) => void
  /** Modo Claude (fase 3): el menú ofrece abrir el chat. */
  puedeClaude: boolean
  abrirChat: () => void
}

export interface Motor {
  revisar: (automatica: boolean) => void
  avisarError: (titulo: string, texto: string) => void
  /** Modo Claude: con un paso, saca la laptop y lo narra; con null, la guarda y celebra. */
  trabajar: (paso: string | null) => void
  /** Modo Claude: ejecuta en orden lo que Claude decidió hacer en la pantalla (navegar, señalar). */
  guiar: (acciones: AccionClaude[]) => void
  destruir: () => void
}

type Boton = [etiqueta: string, valor: string, primario?: boolean]
interface Meta { x: number; el: Element | null; rapido: boolean; listo: () => void; saltos: number }
interface Pt { x: number; y: number }

const U = 66 / 80 // px por unidad del SVG
const GRAVEDAD = 2400 // px/s²
const DORMIR_TRAS_MS = 120_000
const MAX_POR_RONDA = 5 // una pantalla con 50 filas con error no es una ronda de 50 globos
const MODALES = 'dialog[open], [aria-modal="true"], .visor-marco, .visor-oscuro'
const PERCHAS = 'h1, h2, .card-surface, .table-shell, table, form, fieldset, details, [role="alert"], [data-mascota-aviso], .btn-primary, .btn-secondary'
const ANIMO: Record<Expresion, string> = {
  neutral: 'var(--color-success)', feliz: 'var(--color-accent-gold)', curiosa: 'var(--color-info)',
  alerta: 'var(--color-danger)', preocupada: 'var(--color-warning)', dormida: 'var(--color-text-muted)',
  maquiavelica: 'var(--color-calculated)',
}
const CODIGO = ['{ }', '</>', ';', '01', '=>', '()', '[]', '#']
const COLOR_GRAVEDAD: Record<Gravedad, string> = { alta: 'var(--color-danger)', media: 'var(--color-warning)', baja: 'var(--color-info)' }

const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v))
const azar = (a: number, b: number) => a + Math.random() * (b - a)
const uno = <T,>(arr: T[]): T | undefined => arr[Math.floor(Math.random() * arr.length)]

export function crearMotor(dom: ElementosMascota, op: OpcionesMascota): Motor {
  const { mascota, raiz, sombra, globo, insignia } = dom
  const reducir = op.reducirMovimiento
  const temporizadores = new Set<number>()
  const descartados = new Set<string>()
  let M: Personaje = PERSONAJES[op.personaje]
  let partes: Record<string, SVGElement | null> = {}
  let tentaculos: SVGPathElement[][] = []
  let vivo = true
  let raf = 0
  let turno = 0 // cada acción nueva cancela la anterior
  let guiando = false // modo Claude guiando: la revisión automática de cada pantalla espera
  let resolverEleccion: ((v: string) => void) | null = null
  let globoHasta = 0
  let perchasCache: { t: number; els: Element[] } = { t: 0, els: [] }
  let modalCache = { t: 0, abierto: false }

  const P = {
    x: 80, y: 0, vx: 0, vy: 0, surf: null as number | null, enSuelo: false, percha: null as Element | null,
    meta: null as Meta | null, agachada: 0, mira: 1, giro: 1, giroV: 0, sqy: 1, sqyV: 0, inclina: 0, inclinaV: 0,
    fase: 0, t: 0, vuelta: 0, expr: 'neutral' as Expresion, ladeo: 0, ladeoV: 0, oreja: 0, orejaV: 0, cola: 0, colaV: 0,
    brazoI: 0, brazoIV: 0, brazoD: 0, brazoDV: 0, brazos: 'quieta' as 'quieta' | 'senala' | 'arriba' | 'saluda' | 'rasca' | 'teclea',
    trabajando: false, codigoEn: 0,
    senala: null as Pt | null, miraA: null as number | null, mirar: null as Pt | null, mirarHasta: 0,
    pupX: 0, pupY: 0, parpado: 0, parpadeoEn: 2, parpadeoT: -1, temblor: 0, meneo: 10, pose: null as null | 'estira' | 'sienta',
    objetivo: null as Element | null, arrastrando: false, arrVX: 0, arrVY: 0, dormida: false, ocupada: false, oculta: false,
    puntero: null as Pt | null, punteroEn: 0, punteroVel: 0, actividad: performance.now(), zEn: 0, tic: 3,
  }

  /* ---------- geometría de la pantalla ---------- */
  const escala = () => (window.innerWidth < 640 ? .8 : 1)
  const suelo = () => window.innerHeight - 8
  const techo = () => (document.querySelector('header')?.getBoundingClientRect().bottom ?? 56) + 66 * escala()
  // solo sobre el contenido: nunca encima del menú lateral
  const minX = () => (document.getElementById('contenido')?.getBoundingClientRect().left ?? 0) + 26
  const maxX = () => window.innerWidth - 26
  const rect = (el: Element) => el.getBoundingClientRect()
  const yDe = (el: Element | null) => (el ? rect(el).top : suelo())
  const perchaValida = (el: Element) => {
    const r = rect(el)
    return el.isConnected && r.width > 60 && r.top >= techo() && r.top <= suelo() - 20
  }
  function perchas(): Element[] {
    const ahora = performance.now()
    if (ahora - perchasCache.t > 800) {
      const contenido = document.getElementById('contenido')
      perchasCache = { t: ahora, els: contenido ? [...contenido.querySelectorAll(PERCHAS)].filter(perchaValida).slice(0, 40) : [] }
    }
    return perchasCache.els
  }
  function hayModal(): boolean {
    const ahora = performance.now()
    if (ahora - modalCache.t > 400) modalCache = { t: ahora, abierto: Boolean(document.querySelector(MODALES)) }
    return modalCache.abierto
  }

  /* ---------- no estorbar: nunca quedarse encima de texto o de algo que se pueda tocar ---------- */
  const INTERACTIVO = 'a, button, input, select, textarea, label, summary, [role="button"], [role="alert"], [tabindex], [contenteditable]'
  const textoPropio = (el: Element) => [...el.childNodes].some((n) => n.nodeType === Node.TEXT_NODE && Boolean(n.textContent?.trim()))
  /** ¿Lo que quedaría debajo de su cuerpo (parada en `pies`) es solo fondo? */
  function zonaLibre(x: number, pies: number): boolean {
    const s = escala()
    const antes = mascota.style.pointerEvents
    mascota.style.pointerEvents = 'none' // para "ver" lo que hay debajo de ella misma
    try {
      for (const dx of [-22, 0, 22]) {
        for (const dy of [10, 34, 58]) {
          const el = document.elementFromPoint(x + dx * s, pies - dy * s)
          if (!el || el.closest('.mascota-capa')) continue
          if (el.closest(INTERACTIVO) || textoPropio(el)) return false
        }
      }
      return true
    } finally {
      mascota.style.pointerEvents = antes
    }
  }
  /** Un x libre sobre `el` (o el suelo), empezando por el preferido; null si no hay. */
  function sitioLibre(el: Element | null, preferido?: number): number | null {
    const r = el ? rect(el) : null
    const lo = r ? r.left + 14 : minX()
    const hi = r ? r.right - 14 : maxX()
    if (hi <= lo) return null
    const pies = r ? r.top : suelo()
    const xs = [preferido ?? azar(lo, hi), ...Array.from({ length: 6 }, () => azar(lo, hi))]
    return xs.map((x) => clamp(x, lo, hi)).find((x) => zonaLibre(x, pies)) ?? null
  }

  /* ---------- utilidades ---------- */
  const resorte = (k: 'giro' | 'sqy' | 'inclina' | 'ladeo' | 'oreja' | 'cola' | 'brazoI' | 'brazoD', meta: number, kk: number, d: number, dt: number) => {
    const kv = `${k}V` as const
    P[kv] += (kk * (meta - P[k]) - d * P[kv]) * dt
    P[k] += P[kv] * dt
  }
  const despues = (ms: number, fn: () => void) => {
    const h = window.setTimeout(() => { temporizadores.delete(h); fn() }, ms)
    temporizadores.add(h)
  }
  const esperar = (s: number, id: number) =>
    new Promise<void>((ok, no) => despues(s * 1000, () => (id === turno ? ok() : no(new Error('cancelada')))))

  function efecto(clase: string, x: number, y: number, texto = '', vars: Record<string, string> = {}) {
    if (reducir) return
    const e = document.createElement('span')
    e.className = `mascota-fx ${clase}`
    e.textContent = texto
    e.style.left = `${x}px`
    e.style.top = `${y}px`
    for (const [k, v] of Object.entries(vars)) e.style.setProperty(k, v)
    mascota.parentElement?.appendChild(e)
    despues(2100, () => e.remove())
  }
  const polvo = () => { for (let i = 0; i < 7; i++) efecto('polvo', P.x - 3, P.y - 5, '', { '--dx': `${azar(-30, 30)}px`, '--dy': `${azar(-14, -2)}px` }) }
  const chispas = () => { for (let i = 0; i < 8; i++) efecto('chispa', P.x - 6, P.y - 40, '✦', { '--dx': `${azar(-45, 45)}px`, '--dy': `${azar(-50, 10)}px` }) }
  const corazones = () => { for (let i = 0; i < 4; i++) despues(i * 110, () => efecto('corazon', P.x + azar(-18, 10), P.y - 70, '♥')) }
  const golpe = (a: number) => { P.sqyV -= a * 18 * M.elasticidad }
  const saltar = (vy: number, vx = 0) => { if (reducir) return; P.vy = vy; P.vx = vx; P.surf = null; P.enSuelo = false; P.percha = null; golpe(-.3) }

  function expresion(e: Expresion) {
    P.expr = e
    partes.boca?.setAttribute('d', trazoBoca(e, M.boca))
    mascota.style.setProperty('--mascota-animo', ANIMO[e])
    P.meneo = e === 'feliz' ? 28 : e === 'alerta' ? 3 : e === 'dormida' ? 0 : e === 'maquiavelica' ? 5 : 10
    partes.cejas?.setAttribute('visibility', e === 'maquiavelica' ? 'visible' : 'hidden')
  }

  /* ---------- globo ---------- */
  function callar() { globo.hidden = true; globoHasta = 0; globo.classList.remove('pregunta') }
  function decir(texto: string, s = 2) {
    globo.className = 'mascota-globo'
    globo.textContent = texto
    globo.hidden = false
    globoHasta = performance.now() + s * 1000
  }
  function preguntar(titulo: string, texto: string, gravedad: Gravedad | null, botones: Boton[]) {
    globo.className = 'mascota-globo pregunta'
    globo.style.setProperty('--mascota-gravedad', gravedad ? COLOR_GRAVEDAD[gravedad] : 'var(--color-border)')
    globo.replaceChildren()
    if (titulo) { const t = document.createElement('strong'); t.textContent = titulo; globo.appendChild(t) }
    if (texto) { const p = document.createElement('span'); p.textContent = texto; globo.appendChild(p) }
    const fila = document.createElement('div')
    fila.className = 'mascota-botones'
    for (const [etiqueta, valor, primario] of botones) {
      const b = document.createElement('button')
      b.type = 'button'
      b.className = primario ? 'btn-primary' : 'btn-secondary'
      b.textContent = etiqueta
      b.addEventListener('click', () => resolverEleccion?.(valor))
      fila.appendChild(b)
    }
    globo.appendChild(fila)
    globo.hidden = false
    globoHasta = Infinity
  }
  const elegir = (id: number, s: number) =>
    new Promise<string>((ok, no) => {
      let hecho = false
      const fin = (v: string) => { if (hecho) return; hecho = true; resolverEleccion = null; if (id === turno) ok(v); else no(new Error('cancelada')) }
      resolverEleccion = fin
      despues(s * 1000, () => fin('tiempo'))
    })

  function insigniaCon(n: number) { insignia.textContent = String(n); insignia.hidden = n === 0 }

  /* ---------- personaje ---------- */
  function cargarPersonaje(id: PersonajeId) {
    M = PERSONAJES[id]
    // SVG estático propio (personajes.ts), nunca texto del usuario
    raiz.innerHTML = `${M.svg}<g class="p-laptop" visibility="hidden">${LAPTOP}</g>`
    partes = {}
    for (const n of ['cola', 'pieI', 'pieD', 'cuerpo', 'brazoI', 'brazoD', 'cabeza', 'orejaI', 'orejaD', 'pupilas', 'parpados', 'boca', 'laptop']) {
      partes[n] = raiz.querySelector<SVGElement>(`.p-${n}`)
    }
    const cejas = document.createElementNS('http://www.w3.org/2000/svg', 'path')
    cejas.setAttribute('d', trazoCejas(M.cejas))
    cejas.setAttribute('fill', 'none')
    cejas.setAttribute('stroke', M.bocaColor)
    cejas.setAttribute('stroke-width', '1.8')
    cejas.setAttribute('stroke-linecap', 'round')
    partes.cabeza?.appendChild(cejas)
    partes.cejas = cejas
    tentaculos = [...raiz.querySelectorAll('.p-tentaculo')].map((g) => [...g.querySelectorAll('path')])
    for (const i of ['1', '2', '3']) mascota.style.setProperty(`--m${i}`, `var(--mascota-${M.paleta}-${i})`)
    partes.boca?.setAttribute('stroke', M.bocaColor)
    expresion(P.expr)
  }

  /* ---------- física ---------- */
  function irA(x: number, el: Element | null, id: number, rapido = false): Promise<void> {
    const destino = el && perchaValida(el) ? el : null
    x = clamp(x, minX(), maxX())
    if (reducir) {
      P.x = x; P.percha = destino; P.enSuelo = !destino; P.surf = yDe(destino); P.y = P.surf
      return Promise.resolve()
    }
    return new Promise((ok, no) => { P.meta = { x, el: destino, rapido, saltos: 0, listo: () => (id === turno ? ok() : no(new Error('cancelada'))) } })
  }
  function despegar() {
    const m = P.meta
    if (!m) return
    // red de seguridad: si tras 3 saltos no llegó (la página se movió), se queda donde está
    if (++m.saltos > 3) { P.meta = null; m.listo(); return }
    P.x = clamp(P.x, minX(), maxX())
    const dx = m.x - P.x
    const dy = yDe(m.el) - P.y
    let T = clamp(.36 + Math.hypot(dx, dy) / 1200, .38, .8)
    P.vy = (dy - .5 * GRAVEDAD * T * T) / T
    // La cima del arco nunca pasa bajo la cabecera: si lo haría, el techo cortaba el
    // salto y la mascota rebotaba para siempre sin llegar. Se baja la cima al límite
    // y se recalcula el tiempo de vuelo (raíz de bajada de dy = vy·T + g·T²/2).
    const alto = P.y - techo()
    if (alto > 0 && (P.vy * P.vy) / (2 * GRAVEDAD) > alto) {
      P.vy = -Math.sqrt(2 * GRAVEDAD * alto)
      T = (-P.vy + Math.sqrt(Math.max(0, P.vy * P.vy + 2 * GRAVEDAD * dy))) / GRAVEDAD
    }
    P.vx = dx / T
    P.surf = null; P.enSuelo = false; P.percha = null
    golpe(-.35)
  }
  function aterrizar(y: number, percha: Element | null) {
    golpe(clamp(P.vy / 2600, .1, .4))
    polvo()
    P.y = y; P.surf = y; P.percha = percha; P.enSuelo = !percha; P.vy = 0; P.vx *= .25; P.vuelta = 0
  }
  function cruzaPercha(y0: number, y1: number, x: number): Element | null {
    for (const el of perchas()) {
      const r = rect(el)
      if (x > r.left + 6 && x < r.right - 6 && y0 <= r.top && y1 >= r.top) return el
    }
    return null
  }
  function fisica(dt: number) {
    if (P.arrastrando) return
    const piso = suelo()
    if (P.agachada > 0) { P.agachada -= dt; if (P.agachada <= 0) despegar(); return }
    if (P.surf === null) {
      const y0 = P.y
      // integración exacta de la parábola: la de Euler caía ~30 px bajo el arco calculado y no alcanzaba la percha
      P.x += P.vx * dt; P.y += P.vy * dt + .5 * GRAVEDAD * dt * dt; P.vy += GRAVEDAD * dt
      if (P.x < minX()) { P.x = minX(); P.vx = Math.abs(P.vx) * .45 }
      if (P.x > maxX()) { P.x = maxX(); P.vx = -Math.abs(P.vx) * .45 }
      if (P.y < techo()) { P.y = techo(); P.vy = Math.max(0, P.vy) }
      if (P.vuelta) P.vuelta = Math.min(360, P.vuelta + 900 * dt)
      if (P.vy <= 0) return
      const m = P.meta
      if (m) {
        const my = yDe(m.el)
        // margen = lo que avanza en un cuadro: a 1500 px/s se pasaba de largo sin aterrizar nunca
        if (Math.abs(P.x - m.x) < 30 + Math.abs(P.vx) * dt && y0 <= my + 1 && P.y >= my) { P.x = m.x; return aterrizar(my, m.el) }
      } else {
        const p = cruzaPercha(y0, P.y, P.x)
        if (p) return aterrizar(rect(p).top, p)
      }
      if (P.y >= piso) {
        if (!m && P.vy > 700) { P.y = piso; P.vy *= -.4; P.vx *= .75; golpe(.3); polvo() } else aterrizar(piso, null)
      }
      return
    }
    // de pie: la percha se sigue con el desplazamiento de la página; si se va, cae
    if (P.percha) {
      const r = rect(P.percha)
      if (!P.percha.isConnected || P.x < r.left - 4 || P.x > r.right + 4 || r.top < techo() || r.top > piso) {
        P.surf = null; P.percha = null
        return
      }
      P.surf = r.top
    } else P.surf = piso
    P.y = P.surf
    const m = P.meta
    if (m) {
      if (Math.abs(yDe(m.el) - P.surf) > 3) { P.agachada = .14; P.vx = 0; return }
      const dx = m.x - P.x
      const quiere = Math.sign(dx) * Math.min(m.rapido ? 300 : 135, Math.sqrt(2 * 800 * Math.abs(dx)))
      P.vx += clamp(quiere - P.vx, -1500 * dt, 1500 * dt)
      if (Math.abs(dx) < 3 && Math.abs(P.vx) < 30) { P.vx = 0; P.x = m.x; P.meta = null; m.listo(); return }
    } else P.vx *= Math.pow(.002, dt)
    P.x = clamp(P.x + P.vx * dt, minX(), maxX())
  }

  /* ---------- animación ---------- */
  function animar(dt: number, ahora: number) {
    P.t += dt
    const aire = P.surf === null && !P.arrastrando
    const vel = aire ? 0 : Math.abs(P.vx)
    const mv = Math.min(1, vel / 60)
    P.fase += vel * dt * (M.andar === 'saltos' ? .06 : .09)
    if (!P.arrastrando) {
      if (Math.abs(P.vx) > 25) P.mira = Math.sign(P.vx)
      else if (P.miraA !== null) P.mira = Math.sign(P.miraA - P.x) || P.mira
    }
    resorte('giro', P.mira, 260, 24, dt)

    let sq = 1
    if (P.agachada > 0) sq = .72
    else if (aire) sq = 1 + clamp(Math.abs(P.vy) / 4500, 0, .16)
    else if (P.dormida) sq = .92 + .03 * Math.sin(P.t * 1.6)
    else if (P.pose === 'estira') sq = 1.14
    else if (P.pose === 'sienta') sq = .88
    let saltoY = 0
    if (M.andar === 'saltos' && mv > 0) { const h = Math.abs(Math.sin(P.fase)); saltoY = -h * 11 * mv; sq *= 1 + (h - .45) * .3 * mv }
    resorte('sqy', 1 + (sq - 1) * M.elasticidad, 320, 11, dt)
    const sqy = P.sqy
    const sqx = 1 + (1 - sqy) * .9

    const inclinaMeta = P.arrastrando ? clamp(-P.arrVX / 22, -40, 40) : aire ? clamp(P.vx / 35, -18, 18) : clamp(P.vx / 24, -10, 10)
    resorte('inclina', inclinaMeta, P.arrastrando ? 70 : 150, P.arrastrando ? 4 : 10, dt)
    const ladeoMeta = P.expr === 'curiosa' ? 14 : P.expr === 'preocupada' ? -9 : P.expr === 'feliz' ? Math.sin(P.t * 7) * 6 : P.dormida ? 8 : 0
    resorte('ladeo', ladeoMeta, 150, 10, dt)
    P.tic -= dt
    if (P.tic <= 0) { P.orejaV += azar(-350, 350); P.tic = azar(2.5, 6) }
    resorte('oreja', -P.inclina * 1.4 - (aire ? P.vy * .012 : 0), 170, 6, dt)
    resorte('cola', P.meneo * Math.sin(P.t * (P.expr === 'feliz' ? 15 : 5)) - P.vx * .07, 120, 8, dt)

    let bI = 8
    let bD = -8
    if (P.brazos === 'senala' && P.senala) {
      const lado = Math.sign(P.giro) || 1
      const [sx, sy] = M.pivotes.brazoD
      const lx = ((P.senala.x - P.x) / (U * escala())) * lado - sx
      const ly = (P.senala.y - P.y) / (U * escala()) - sy
      bD = (Math.atan2(-lx, ly) * 180) / Math.PI
      bI = 20 + Math.sin(P.t * 3) * 4
    } else if (P.brazos === 'arriba' || P.arrastrando) { bI = 150 + Math.sin(P.t * 18) * 12; bD = -bI }
    else if (P.brazos === 'saluda') { bI = 10; bD = -135 + Math.sin(P.t * 14) * 28 }
    else if (P.brazos === 'rasca') { bI = 10; bD = -165 + Math.sin(P.t * 24) * 12 }
    else if (P.brazos === 'teclea') { bI = 30 + Math.sin(P.t * 28) * 12; bD = -30 - Math.sin(P.t * 28 + 1.3) * 12 }
    else if (mv > 0 && !aire) { bI = Math.sin(P.fase) * 28; bD = -bI }
    else if (aire) { bI = 70; bD = -70 }
    resorte('brazoI', bI, 220, 14, dt)
    resorte('brazoD', bD, 220, 14, dt)

    const objetivo = P.senala ?? (P.puntero && ahora - P.punteroEn < 2500 ? P.puntero : ahora < P.mirarHasta ? P.mirar : null)
    let ox = 1
    let oy = .3
    if (objetivo) {
      const lado = Math.sign(P.giro) || 1
      const dx = (objetivo.x - P.x) * lado
      const dy = objetivo.y - (P.y - 40)
      const d = Math.hypot(dx, dy) || 1
      ox = (dx / d) * 2.5; oy = (dy / d) * 2.2
    }
    P.pupX += (ox - P.pupX) * Math.min(1, dt * 14)
    P.pupY += (oy - P.pupY) * Math.min(1, dt * 14)
    P.parpadeoEn -= dt
    if (P.parpadeoEn <= 0) { P.parpadeoT = 0; P.parpadeoEn = Math.random() < .2 ? .28 : azar(1.8, 4.5) }
    let parpado = P.expr === 'feliz' ? .35 : P.expr === 'maquiavelica' ? .42 : 0
    if (P.parpadeoT >= 0) {
      P.parpadeoT += dt
      parpado = Math.max(parpado, Math.sin(Math.min(1, P.parpadeoT / .17) * Math.PI))
      if (P.parpadeoT > .17) P.parpadeoT = -1
    }
    if (P.dormida) parpado = 1
    P.parpado += (parpado - P.parpado) * Math.min(1, dt * 30)
    const temblorX = P.temblor > 0 ? Math.sin(P.t * 70) * 2.2 * P.temblor : 0
    P.temblor = Math.max(0, P.temblor - dt * 1.4)

    /* --- dibujar --- */
    const s = escala()
    const piso = P.surf ?? (P.meta ? yDe(P.meta.el) : suelo())
    const alto = Math.max(0, piso - P.y - saltoY)
    const ks = clamp(1 - alto / 260, .35, 1)
    sombra.setAttribute('transform', `translate(0 ${(piso - P.y) / (U * s)}) scale(${ks * sqx} ${ks})`)
    const pivote = P.arrastrando ? -46 : P.vuelta ? -28 : 0
    raiz.setAttribute('transform', `translate(${temblorX} ${saltoY / U}) rotate(${P.inclina + P.vuelta * (Math.sign(P.giro) || 1)} 0 ${pivote}) scale(${P.giro * sqx} ${sqy})`)
    const respira = 1 + .022 * Math.sin(P.t * (P.dormida ? 1.6 : 2.6))
    const fA = Math.sin(P.fase)
    const fB = Math.sin(P.fase + Math.PI)
    const bamboleo = M.andar === 'patas' ? -Math.abs(fA) * 2.4 * mv : 0
    const rot = (n: string, a: number, [px, py]: [number, number]) => partes[n]?.setAttribute('transform', `rotate(${a} ${px} ${py})`)
    partes.cuerpo?.setAttribute('transform', `translate(0 ${bamboleo}) scale(1 ${respira})`)
    rot('cabeza', P.ladeo, M.pivotes.cabeza)
    rot('orejaI', P.oreja, M.pivotes.orejaI)
    rot('orejaD', P.oreja * .8, M.pivotes.orejaD)
    rot('cola', P.cola, M.pivotes.cola)
    rot('brazoI', P.brazoI, M.pivotes.brazoI)
    rot('brazoD', P.brazoD, M.pivotes.brazoD)
    const pieY = (a: number) => (aire ? -2 : -Math.max(0, a) * 5 * mv)
    partes.pieI?.setAttribute('transform', `translate(${aire ? -2 : Math.cos(P.fase) * 3 * mv} ${pieY(fA)})`)
    partes.pieD?.setAttribute('transform', `translate(${aire ? 2 : Math.cos(P.fase + Math.PI) * 3 * mv} ${pieY(fB)})`)
    tentaculos.forEach(([grueso, ventosas], i) => {
      const { raiz: [rx, ry], punta: [tx0, ty0] } = TENTACULOS[i]
      const onda = Math.sin(P.t * (2.2 + mv * 6) + i * 1.3)
      const tx = tx0 + onda * (1.5 + mv * 3) - P.vx * .02 + (aire ? (tx0 - rx) * .5 : 0)
      const ty = aire ? ty0 + 4 : ty0 - Math.max(0, Math.sin(P.fase + i * Math.PI / 2)) * 5 * mv
      const cx = (rx + tx) / 2 + onda * 4 - P.vx * .03
      const d = `M${rx},${ry} Q${cx},${(ry + ty) / 2 + 2} ${tx},${ty}`
      grueso.setAttribute('d', d)
      ventosas.setAttribute('d', d)
    })
    partes.pupilas?.setAttribute('transform', `translate(${P.pupX} ${P.pupY})`)
    partes.parpados?.setAttribute('transform', `translate(0 ${M.ojoArriba}) scale(1 ${Math.max(.001, P.parpado)}) translate(0 ${-M.ojoArriba})`)
    mascota.style.transform = `translate(${P.x - 33 * s}px, ${P.y - 66 * s}px) scale(${s})`

    if (!globo.hidden) {
      if (ahora > globoHasta) callar()
      else {
        const gw = globo.offsetWidth
        const gh = globo.offsetHeight
        let gy = P.y - 74 * s * sqy - gh + saltoY
        if (gy < techo() - 66 * s + 4) {
          // sin lugar arriba: debajo de lo que señala, nunca encima de ello
          const o = P.objetivo ? rect(P.objetivo) : null
          gy = o && o.bottom + 8 + gh <= window.innerHeight - 8 ? o.bottom + 8 : P.y + 8
        }
        globo.style.left = `${clamp(P.x - gw / 2, 8, window.innerWidth - gw - 8)}px`
        globo.style.top = `${clamp(gy, 8, window.innerHeight - gh - 8)}px`
      }
    }
    insignia.style.transform = `translate(${P.x + 14 * s}px, ${P.y - 74 * s + saltoY}px)`
    insignia.style.visibility = globo.hidden && !P.dormida ? 'visible' : 'hidden'
    if (P.dormida && ahora > P.zEn) { efecto('zeta', P.x + 10, P.y - 66 * s, 'z'); P.zEn = ahora + 1100 }
    partes.laptop?.setAttribute('visibility', P.trabajando ? 'visible' : 'hidden')
    if (P.trabajando && ahora > P.codigoEn) {
      efecto('codigo', P.x + azar(-16, 12), P.y - 24 * s, uno(CODIGO), { '--dx': `${azar(-26, 26)}px` })
      P.codigoEn = ahora + 320
    }
  }

  /* ---------- comportamiento ---------- */
  function actuar(fn: (id: number) => Promise<unknown>) {
    const id = ++turno
    P.meta = null; P.brazos = 'quieta'; P.senala = null; P.pose = null; P.miraA = null; P.objetivo = null; P.trabajando = false
    if (globo.classList.contains('pregunta')) callar()
    fn(id).catch((err: unknown) => {
      // "cancelada" = la reemplazó una acción más nueva; cualquier otra cosa se avisa y la mascota queda quieta
      if (!(err instanceof Error && err.message === 'cancelada')) console.warn('[mascota]', err)
    })
  }
  const enReposo = () => actuar(vida)

  async function vida(id: number) {
    P.ocupada = false
    if (P.expr !== 'neutral') expresion('neutral')
    for (;;) {
      await esperar(azar(1, 2.6), id)
      if (reducir) continue
      const r = Math.random()
      if (r < .4) {
        const el = uno(perchas())
        const x = el ? sitioLibre(el) : null
        if (el && x !== null) await irA(x, el, id, Math.random() < .3)
      } else if (r < .55) {
        const x = sitioLibre(P.percha, P.x + azar(-200, 200))
        if (x !== null) await irA(x, P.percha, id)
      } else if (r < .63) {
        const x = sitioLibre(null, P.x + azar(-80, 80))
        if (x !== null) await irA(x, null, id)
      } else if (r < .7) {
        P.miraA = P.x - 100; await esperar(.5, id); P.miraA = P.x + 100; await esperar(.5, id); P.miraA = null
      } else if (r < .76) {
        P.pose = 'estira'; P.brazos = 'arriba'; await esperar(1.1, id); P.pose = null; P.brazos = 'quieta'
      } else if (r < .82) {
        expresion('curiosa'); P.brazos = 'rasca'; await esperar(1.2, id); P.brazos = 'quieta'; expresion('neutral')
      } else if (r < .88) {
        saltar(-720); P.vuelta = 1; await esperar(.9, id)
      } else if (P.puntero && performance.now() - P.punteroEn < 3000) {
        const x = sitioLibre(P.percha, P.puntero.x + (P.puntero.x > P.x ? -40 : 40))
        if (x === null) continue
        expresion('feliz')
        await irA(x, P.percha, id, true)
        P.brazos = 'saluda'; await esperar(1, id); P.brazos = 'quieta'; expresion('neutral')
      } else {
        P.pose = 'sienta'; await esperar(azar(1.5, 3), id); P.pose = null
      }
    }
  }

  // tapado por la cabecera fija o fuera de la ventana (la campana, que vive en la cabecera, sí se ve)
  const fueraDeVista = (el: Element) => {
    const r = rect(el)
    const cabecera = document.querySelector('header')?.getBoundingClientRect().bottom ?? 0
    return (!el.closest('header') && r.bottom < cabecera) || r.top > window.innerHeight
  }

  async function inspeccionar(h: Hallazgo, id: number, enRonda: boolean, automatica: boolean): Promise<string> {
    if (fueraDeVista(h.elemento)) {
      expresion('curiosa')
      const donde = rect(h.elemento).top > window.innerHeight ? 'más abajo' : 'más arriba'
      preguntar(h.titulo, `${h.texto} Está ${donde} en la pantalla.`.trim(), h.gravedad, [['Mostrármelo', 'mostrar', true], ['Ahora no', 'parar']])
      const v = await elegir(id, 14)
      callar()
      if (v !== 'mostrar') return 'parar'
      h.elemento.scrollIntoView({ block: 'center', behavior: reducir ? 'auto' : 'smooth' })
      await esperar(.7, id)
    }
    const b = rect(h.elemento)
    expresion('curiosa')
    const preferido = b.left + Math.min(b.width * .75, b.width - 20)
    await irA(sitioLibre(h.elemento, preferido) ?? preferido, h.elemento, id, true)
    const r = rect(h.elemento)
    P.senala = { x: r.left + Math.min(50, r.width / 2), y: r.top + r.height / 2 }
    P.miraA = P.senala.x
    P.brazos = 'senala'
    expresion(h.gravedad === 'alta' ? 'alerta' : 'preocupada')
    if (h.gravedad === 'alta') { P.temblor = 1; golpe(.25) }
    h.elemento.classList.add('mascota-objetivo')
    P.objetivo = h.elemento
    h.elemento.style.setProperty('--mascota-gravedad', COLOR_GRAVEDAD[h.gravedad])
    const llevar: Boton | null = h.ir ? ['Llévame a corregirlo', 'ir', true] : h.enfocable ? ['Llévame al campo', 'enfocar', true] : null
    const seguir: Boton = enRonda ? ['Siguiente', 'siguiente', !llevar] : ['Entendido', 'siguiente', !llevar]
    preguntar(h.titulo, h.texto, h.gravedad, [
      ...(llevar ? [llevar] : []), seguir, ['Ya lo vi', 'visto'], ...(enRonda ? [['Ahora no', 'parar'] as Boton] : []),
    ])
    let v: string
    try { v = await elegir(id, automatica ? 12 : 20) } finally { h.elemento.classList.remove('mascota-objetivo'); P.objetivo = null }
    callar()
    P.brazos = 'quieta'; P.senala = null; P.miraA = null
    // Las dos acciones nacen de un toque del usuario en el globo: la mascota sola nunca navega ni enfoca.
    if (v === 'ir' && h.ir) { op.navegar(h.ir); return 'parar' }
    if (v === 'enfocar') {
      h.elemento.scrollIntoView({ block: 'center', behavior: reducir ? 'auto' : 'smooth' })
      h.elemento.focus({ preventScroll: true })
      return 'parar'
    }
    if (v === 'visto') {
      descartados.add(h.clave)
      expresion('feliz'); P.brazos = 'saluda'; decir('¡gracias!', 1); chispas()
      await esperar(.7, id)
      P.brazos = 'quieta'
    }
    return automatica && v === 'tiempo' ? 'parar' : v
  }

  async function ronda(id: number, automatica: boolean) {
    P.ocupada = true
    if (P.dormida) despertar(false)
    // espera a que la pantalla termine de cargar (esqueletos de carga), como mucho 6 s
    for (let i = 0; i < 15 && document.querySelector('#contenido .skeleton-loading'); i++) await esperar(.4, id)
    await esperar(automatica ? .8 : .1, id)
    const todos = op.recolectar().filter((h) => !descartados.has(h.clave))
    const pendientes = todos.slice(0, MAX_POR_RONDA)
    insigniaCon(todos.length)
    if (!pendientes.length) {
      if (!automatica) { expresion('feliz'); decir('Todo en orden en esta pantalla', 2.2); chispas(); saltar(-600); await esperar(2.2, id) }
      return enReposo()
    }
    expresion('curiosa')
    decir(
      todos.length === 1 ? 'Encontré algo para revisar'
        : todos.length > MAX_POR_RONDA ? `Encontré ${todos.length}: te muestro las ${MAX_POR_RONDA} más importantes`
          : `Encontré ${todos.length} cosas para revisar`,
      1.6,
    )
    P.miraA = P.x - 100; await esperar(.45, id); P.miraA = P.x + 100; await esperar(.45, id); P.miraA = null
    for (const h of pendientes) {
      if ((await inspeccionar(h, id, true, automatica)) === 'parar') break
    }
    const quedan = op.recolectar().filter((h) => !descartados.has(h.clave)).length
    insigniaCon(quedan)
    expresion('feliz'); saltar(-600); chispas()
    decir(quedan ? `Quedan ${quedan}. Tócame para repasarlas.` : '¡Todo revisado!', 2.4)
    await esperar(2.4, id)
    enReposo()
  }

  /** Modo Claude: navega y señala en orden. Mientras guía, la revisión automática de cada pantalla
   * espera (si no, al navegar cancelaría el resto de la guía). */
  async function guiar(id: number, acciones: AccionClaude[]) {
    P.ocupada = true
    guiando = true
    try {
      for (const a of acciones) {
        if (a.tipo === 'navegar') {
          decir('¡Vamos!', 1.2)
          op.navegar(a.ruta)
          await esperar(.7, id)
          for (let i = 0; i < 15 && document.querySelector('#contenido .skeleton-loading'); i++) await esperar(.4, id)
          continue
        }
        const el = buscarElemento(a.texto)
        if (!el) {
          expresion('preocupada')
          decir(`No encontré «${a.texto}» en tu pantalla`, 2.4)
          await esperar(2.4, id)
          continue
        }
        if (fueraDeVista(el)) {
          el.scrollIntoView({ block: 'center', behavior: reducir ? 'auto' : 'smooth' })
          await esperar(.7, id)
        }
        const b = rect(el)
        expresion('curiosa')
        const preferido = b.left + Math.min(b.width * .75, b.width - 20)
        await irA(sitioLibre(el, preferido) ?? preferido, el, id, true)
        const r = rect(el)
        P.senala = { x: r.left + Math.min(50, r.width / 2), y: r.top + r.height / 2 }
        P.miraA = P.senala.x
        P.brazos = 'senala'
        P.objetivo = el
        el.classList.add('mascota-objetivo')
        el.style.setProperty('--mascota-gravedad', 'var(--color-info)')
        expresion('feliz')
        preguntar(a.texto, a.explicacion, 'baja', [['Entendido', 'ok', true]])
        try { await elegir(id, 20) } finally { el.classList.remove('mascota-objetivo'); P.objetivo = null }
        callar()
        P.brazos = 'quieta'; P.senala = null; P.miraA = null
      }
    } finally {
      guiando = false
    }
    enReposo()
  }

  async function avisoDeError(id: number, titulo: string, texto: string) {
    P.ocupada = true
    if (P.dormida) despertar(false)
    expresion('alerta'); P.temblor = 1.2; golpe(.35)
    const activo = document.activeElement
    const boton = activo instanceof HTMLElement && activo.closest('#contenido') ? activo : null
    if (boton) {
      const b = rect(boton)
      await irA(sitioLibre(boton, b.left + b.width / 2) ?? b.left + b.width / 2, boton, id, true)
      P.senala = { x: b.left + b.width / 2, y: b.top + b.height / 2 }
      P.brazos = 'senala'
      P.objetivo = boton
    }
    expresion('preocupada')
    preguntar(titulo, texto, 'alta', [['Entendido', 'ok', true]])
    await elegir(id, 20)
    callar()
    enReposo()
  }

  /** Quedó tapando algo (la página se movió debajo de ella): se va a un sitio libre o, si no hay, se vuelve transparente. */
  async function reubicar(id: number) {
    P.ocupada = true
    const piso = sitioLibre(null, P.x)
    const destino: [Element | null, number] | null = piso !== null
      ? [null, piso]
      : perchas().slice(0, 12).map((el): [Element, number | null] => [el, sitioLibre(el)]).find((o): o is [Element, number] => o[1] !== null) ?? null
    if (!destino) { mascota.classList.add('transparente'); return enReposo() }
    mascota.classList.remove('transparente')
    decir('¡uy, te tapaba!', 1.2)
    await irA(destino[1], destino[0], id, true)
    enReposo()
  }

  /** Modo Claude: sentada en un sitio libre, con la laptop, cara maquiavélica y tecleando. */
  async function trabajando(id: number) {
    P.ocupada = true
    if (P.dormida) despertar(false)
    const x = sitioLibre(null, P.x)
    if (x !== null && Math.abs(x - P.x) > 4) await irA(x, null, id, true)
    P.trabajando = true; P.pose = 'sienta'; P.brazos = 'teclea'
    expresion('maquiavelica')
    for (;;) await esperar(5, id)
  }

  async function dormir(id: number) {
    P.ocupada = false; P.dormida = true; P.pose = 'sienta'
    expresion('dormida'); callar()
    for (;;) await esperar(5, id)
  }
  function despertar(conVida = true) {
    P.dormida = false; P.pose = null
    expresion('neutral'); decir('*bosteza*', 1.2); saltar(-350)
    if (conVida) enReposo()
  }

  async function menu(id: number) {
    P.ocupada = true
    const n = insignia.hidden ? 0 : Number(insignia.textContent)
    preguntar(`Hola, soy ${M.nombre}`, '', null, [
      [n ? `Revisar esta pantalla (${n})` : 'Revisar esta pantalla', 'revisar', true],
      ...(op.puedeClaude ? [['Modo Claude', 'claude'] as Boton] : []),
      ['Cambiar de personaje', 'personaje'], ['Dormir', 'dormir'], ['Ocultar', 'ocultar'],
    ])
    const v = await elegir(id, 12)
    callar()
    if (v === 'claude') { op.abrirChat(); return enReposo() }
    if (v === 'revisar') return actuar((i) => ronda(i, false))
    if (v === 'dormir') return actuar(dormir)
    if (v === 'ocultar') { op.alOcultar(); return }
    if (v === 'personaje') {
      preguntar('¿Quién te acompaña?', '', null, Object.entries(PERSONAJES).map(([k, p]): Boton => [p.nombre.toLowerCase() === p.especie ? p.nombre : `${p.nombre} · ${p.especie}`, k, p === M]))
      const elegido = await elegir(id, 15)
      callar()
      if (elegido in PERSONAJES) {
        cargarPersonaje(elegido as PersonajeId)
        op.alElegirPersonaje(elegido as PersonajeId)
        chispas(); golpe(.4); saltar(-500)
        decir(`¡Hola! Soy ${M.nombre}`, 1.6)
      }
    }
    enReposo()
  }

  /* ---------- lo que hace el usuario (solo se escucha, nunca se bloquea) ---------- */
  function actividad() {
    P.actividad = performance.now()
    if (P.dormida) despertar()
  }
  function alMoverPuntero(e: PointerEvent) {
    const p = { x: e.clientX, y: e.clientY }
    const ahora = performance.now()
    if (P.puntero) P.punteroVel = Math.hypot(p.x - P.puntero.x, p.y - P.puntero.y) / Math.max(.008, (ahora - P.punteroEn) / 1000)
    P.puntero = p; P.punteroEn = ahora
    actividad()
    const cerca = Math.hypot(p.x - P.x, p.y - (P.y - 30)) < 62
    if (e.pointerType === 'mouse' && cerca && P.punteroVel > 1100 && !P.ocupada && !P.arrastrando && P.surf !== null && !reducir) {
      const lejos = P.x >= p.x ? 1 : -1
      actuar(async (id) => {
        saltar(-480, lejos * 340); expresion('alerta'); decir('¡perdón!', 1)
        await esperar(1.1, id)
        enReposo()
      })
    }
  }
  function alHacerClic(e: MouseEvent) {
    if (!(e.target instanceof Element) || e.target.closest('.mascota-capa')) return
    actividad()
    P.mirar = { x: e.clientX, y: e.clientY }
    P.mirarHasta = performance.now() + 1500
  }

  let toque: { x: number; y: number; lx: number; ly: number; lt: number; arrastre: boolean } | null = null
  function alBajar(e: PointerEvent) {
    actividad()
    mascota.setPointerCapture(e.pointerId)
    toque = { x: e.clientX, y: e.clientY, lx: e.clientX, ly: e.clientY, lt: performance.now(), arrastre: false }
  }
  function alArrastrar(e: PointerEvent) {
    if (!toque) return
    if (!toque.arrastre && Math.hypot(e.clientX - toque.x, e.clientY - toque.y) > 6) {
      toque.arrastre = true
      turno++
      P.trabajando = false
      P.meta = null; P.ocupada = false; P.arrastrando = true; P.surf = null; P.percha = null; P.enSuelo = false; P.senala = null
      callar(); expresion('alerta'); decir('¡eh!', 1)
      despues(600, () => { if (P.arrastrando) expresion('feliz') })
    }
    if (toque.arrastre) {
      const ahora = performance.now()
      const dt = Math.max(.008, (ahora - toque.lt) / 1000)
      P.arrVX = P.arrVX * .6 + ((e.clientX - toque.lx) / dt) * .4
      P.arrVY = P.arrVY * .6 + ((e.clientY - toque.ly) / dt) * .4
      toque.lx = e.clientX; toque.ly = e.clientY; toque.lt = ahora
      P.x = clamp(e.clientX, minX(), maxX())
      P.y = clamp(e.clientY + 44, techo(), suelo())
    }
  }
  function alSoltar() {
    if (!toque) return
    const fueArrastre = toque.arrastre
    toque = null
    if (fueArrastre) {
      P.arrastrando = false
      P.vx = clamp(P.arrVX, -1500, 1500); P.vy = clamp(P.arrVY, -1500, 900); P.arrVX = 0; P.arrVY = 0
      if (reducir) { P.vx = 0; P.vy = 0 }
      decir(Math.abs(P.vx) + Math.abs(P.vy) > 700 ? '¡wiiiii!' : '¡uf!', 1.2)
      actuar(async (id) => { await esperar(1.6, id); enReposo() })
    } else if (P.dormida) {
      despertar()
    } else {
      corazones(); expresion('feliz'); golpe(.3); saltar(-330)
      actuar(menu)
    }
  }

  /* ---------- bucle ---------- */
  let ultimo = performance.now()
  let revisarSitioEn = 0
  function cuadro(ahora: number) {
    if (!vivo) return
    try {
      const dt = Math.min(1 / 30, (ahora - ultimo) / 1000)
      ultimo = ahora
      const oculta = hayModal()
      if (oculta !== P.oculta) {
        P.oculta = oculta
        mascota.classList.toggle('oculta', oculta)
        if (oculta) { callar(); insignia.style.visibility = 'hidden' }
      }
      if (!document.hidden && !oculta) {
        fisica(dt)
        animar(dt, ahora)
        if (!P.ocupada && !P.dormida && !P.arrastrando && ahora - P.actividad > DORMIR_TRAS_MS) actuar(dormir)
        // cada segundo, quieta: ¿tapa algo? (la página pudo moverse debajo de ella)
        if (ahora > revisarSitioEn && !P.arrastrando && !P.meta && P.surf !== null && Math.abs(P.vx) < 5) {
          revisarSitioEn = ahora + 1000
          const libre = zonaLibre(P.x, P.y)
          if (libre) mascota.classList.remove('transparente')
          else if (!P.ocupada && !P.dormida) actuar(reubicar)
          else mascota.classList.add('transparente')
        }
      }
      raf = requestAnimationFrame(cuadro)
    } catch (err) {
      console.warn('[mascota] se apagó por un error interno', err)
      destruir()
    }
  }

  function destruir() {
    vivo = false
    turno++
    cancelAnimationFrame(raf)
    temporizadores.forEach((h) => clearTimeout(h))
    temporizadores.clear()
    window.removeEventListener('pointermove', alMoverPuntero)
    window.removeEventListener('click', alHacerClic, true)
    window.removeEventListener('keydown', actividad)
    mascota.removeEventListener('pointerdown', alBajar)
    mascota.removeEventListener('pointermove', alArrastrar)
    mascota.removeEventListener('pointerup', alSoltar)
    mascota.removeEventListener('pointercancel', alSoltar)
    document.querySelectorAll('.mascota-objetivo').forEach((el) => el.classList.remove('mascota-objetivo'))
    mascota.classList.add('oculta')
    callar()
    insignia.hidden = true
  }

  /* ---------- arranque ---------- */
  cargarPersonaje(op.personaje)
  P.x = Math.min(window.innerWidth - 60, 120)
  P.y = suelo()
  P.surf = suelo()
  P.enSuelo = true
  window.addEventListener('pointermove', alMoverPuntero, { passive: true })
  window.addEventListener('click', alHacerClic, { capture: true, passive: true })
  window.addEventListener('keydown', actividad, { passive: true })
  mascota.addEventListener('pointerdown', alBajar)
  mascota.addEventListener('pointermove', alArrastrar)
  mascota.addEventListener('pointerup', alSoltar)
  mascota.addEventListener('pointercancel', alSoltar)
  raf = requestAnimationFrame(cuadro)
  enReposo()

  return {
    revisar: (automatica) => { if (vivo && !(automatica && guiando)) actuar((id) => ronda(id, automatica)) },
    guiar: (acciones) => { if (vivo && acciones.length) actuar((id) => guiar(id, acciones)) },
    avisarError: (titulo, texto) => { if (vivo) actuar((id) => avisoDeError(id, titulo, texto)) },
    trabajar: (paso) => {
      if (!vivo) return
      if (paso === null) {
        if (!P.trabajando) return
        actuar(async (id) => { expresion('feliz'); saltar(-520); chispas(); decir('¡Listo!', 1.4); await esperar(1.4, id); enReposo() })
        return
      }
      if (!P.trabajando) actuar(trabajando)
      decir(paso, 600)
    },
    destruir,
  }
}
