/** Motor de la mascota (docs/MASCOTA.md): física, animación y comportamiento.
 *
 * Reglas que este archivo no rompe nunca:
 * - Solo LEE la página: no hace clic, no escribe en campos, no llama a la API.
 * - La capa entera tiene `pointer-events: none`; solo el cuerpo y el globo
 *   reciben toques. Si pasas apurado junto a ella, se aparta.
 * - Ante un diálogo, la cámara, un visor o el menú móvil, se esconde.
 * - Sus números (emotes.ts) solo salen cuando nadie toca nada, con sitio libre alrededor, y se cortan al primer toque.
 * - Mientras se escribe o se guarda, quieta.
 * - Cualquier excepción interna la apaga en silencio: nunca rompe la app.
 * Se mueve con DOM directo (no con estado de React) para no re-renderizar la
 * app 60 veces por segundo. */
import { BIT_SVG, BOCAS, OJO_ARRIBA, type Expresion } from './bit'
import { CARAS, CENTRO, EMOTES, PIVOTE, ZONA_SHOW, type Efecto, type Emote, type Parte, type ParteId, type Pose } from './emotes'
import type { Gravedad, Hallazgo } from './hallazgos'
import type { AccionMascota } from './comandos'
import { buscarElemento } from './pantalla'

export interface ElementosMascota {
  mascota: HTMLDivElement
  raiz: SVGGElement
  sombra: SVGEllipseElement
  globo: HTMLDivElement
  insignia: HTMLDivElement
}

export interface OpcionesMascota {
  /** Se pregunta cada vez: el ajuste «Animaciones» puede cambiar con la mascota en pantalla. */
  reducirMovimiento: () => boolean
  /** ¿Se está guardando algo? */
  guardando: () => boolean
  recolectar: () => Hallazgo[]
  alOcultar: () => void
  /** Navega dentro de la app; solo se llama cuando el usuario toca "Llévame a corregirlo". */
  navegar: (ruta: string) => void
  /** "Escríbeme": abre el chat del bot de texto. */
  abrirChat: () => void
}

export interface Motor {
  revisar: (automatica: boolean) => void
  avisarError: (titulo: string, texto: string) => void
  /** Bot de texto: ejecuta en orden lo que entendió (navegar, señalar). */
  guiar: (acciones: AccionMascota[]) => void
  destruir: () => void
}

type Boton = [etiqueta: string, valor: string, primario?: boolean, menu?: { icono: string; largo: string }]
interface Meta { x: number; el: Element | null; rapido: boolean; listo: () => void; saltos: number }
interface Pt { x: number; y: number }

const U = 66 / 80 // px por unidad del SVG
const GRAVEDAD = 2400 // px/s²
const ELASTICIDAD = .7
const QUIETA_TRAS_MS = 120_000 // sin nadie: deja de pasear
const ESCRIBE_MS = 4000 // tras una tecla en un campo
const SHOW_TRAS_MS = 20_000 // sin que nadie toque nada
const CORTE_S = .25 // lo que tarda en armarse si la interrumpen
const CAMPOS = 'input, textarea, select, [contenteditable=""], [contenteditable="true"]'
const MAX_POR_RONDA = 5 // una pantalla con 50 filas con error no es una ronda de 50 globos
const MODALES = 'dialog[open], [aria-modal="true"], .visor-marco, .visor-oscuro'
const PERCHAS = 'h1, h2, .card-surface, .table-shell, table, form, fieldset, details, [role="alert"], [data-mascota-aviso], .btn-primary, .btn-secondary'
const ANIMO: Record<Expresion, string> = {
  neutral: 'var(--color-success)', feliz: 'var(--color-accent-gold)', curiosa: 'var(--color-info)',
  alerta: 'var(--color-danger)', preocupada: 'var(--color-warning)',
}
/** Iconos del menú: SVG fijo propio. */
const ICONOS = {
  revisar: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21"/>',
  chat: '<path d="M4 5h16v11H10l-5 4v-4H4z"/>',
  ocultar: '<path d="M3 12c3-5 6-7 9-7s6 2 9 7c-3 5-6 7-9 7s-6-2-9-7z"/><circle cx="12" cy="12" r="2.6"/><path d="M4 20 20 4"/>',
}
const PARTES: Record<string, string> = { C: 'cuerpo', H: 'cabeza', A: 'antena', I: 'brazoI', D: 'brazoD', i: 'pieI', d: 'pieD' }
const COLOR_GRAVEDAD: Record<Gravedad, string> = { alta: 'var(--color-danger)', media: 'var(--color-warning)', baja: 'var(--color-info)' }

const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v))
const azar = (a: number, b: number) => a + Math.random() * (b - a)
const uno = <T,>(arr: T[]): T | undefined => arr[Math.floor(Math.random() * arr.length)]
/** El mismo giro, por el camino corto: al mezclar una vuelta entera no se desenrolla. */
const corto = (r: number) => ((r + 180) % 360 + 360) % 360 - 180

export function crearMotor(dom: ElementosMascota, op: OpcionesMascota): Motor {
  const { mascota, raiz, sombra, globo, insignia } = dom
  const reducir = op.reducirMovimiento
  const celular = typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches
  const temporizadores = new Set<number>()
  const descartados = new Set<string>()
  const partes: Record<string, SVGElement | null> = {}
  let ranuras: Record<string, SVGElement> = {}
  /** El número en curso. `resto`: lo cortaron, segundos que le quedan para armarse. */
  let show: { e: Emote; s: number; fx: [number, Efecto][]; resto: number | null; cara: string; boca: string; animo: string } | null = null
  let bolsa: Emote[] = [] // todos los números una vez antes de repetir
  let proximoShow = 0
  let tecleoEn = -Infinity
  let vivo = true
  let raf = 0
  let turno = 0 // cada acción nueva cancela la anterior
  let guiando = false // el bot guiando: la revisión automática de cada pantalla espera
  let resolverEleccion: ((v: string) => void) | null = null
  let globoHasta = 0
  let perchasCache: { t: number; els: Element[] } = { t: 0, els: [] }
  let modalCache = { t: 0, abierto: false }

  const P = {
    x: 80, y: 0, vx: 0, vy: 0, surf: null as number | null, enSuelo: false, percha: null as Element | null,
    meta: null as Meta | null, agachada: 0, mira: 1, giro: 1, giroV: 0, sqy: 1, sqyV: 0, inclina: 0, inclinaV: 0,
    fase: 0, t: 0, vuelta: 0, expr: 'neutral' as Expresion, ladeo: 0, ladeoV: 0, antena: 0, antenaV: 0,
    brazoI: 0, brazoIV: 0, brazoD: 0, brazoDV: 0, brazos: 'quieta' as 'quieta' | 'senala' | 'arriba' | 'saluda' | 'rasca',
    senala: null as Pt | null, miraA: null as number | null, mirar: null as Pt | null, mirarHasta: 0,
    pupX: 0, pupY: 0, parpado: 0, parpadeoEn: 2, parpadeoT: -1, temblor: 0, pose: null as null | 'estira' | 'sienta',
    objetivo: null as Element | null, arrastrando: false, arrVX: 0, arrVY: 0, ocupada: false, oculta: false,
    puntero: null as Pt | null, punteroEn: 0, punteroVel: 0, actividad: performance.now(), tic: 3,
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
  /** ¿Lo que quedaría debajo de su cuerpo (parada en `pies`) es solo fondo? Con `show`, todo lo que ocupa un número. */
  function zonaLibre(x: number, pies: number, deShow = false): boolean {
    const [lado, alto, desde] = deShow ? [ZONA_SHOW.lado * U, ZONA_SHOW.alto * U, -11] : [22, 58, 10]
    const pasos = deShow ? [0, 1 / 6, 1 / 3, .5, 2 / 3, 5 / 6, 1] : [0, .5, 1]
    const s = escala()
    const antes = mascota.style.pointerEvents
    mascota.style.pointerEvents = 'none' // para "ver" lo que hay debajo de ella misma
    try {
      for (const fx of pasos) {
        for (const fy of pasos) {
          const el = document.elementFromPoint(x + (fx * 2 - 1) * lado * s, pies - (desde + fy * (alto - desde)) * s)
          if (el?.closest('.mascota-chat')) return false // detrás del chat quedaría escondida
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
  function sitioLibre(el: Element | null, preferido?: number, deShow = false): number | null {
    const r = el ? rect(el) : null
    const lo = r ? r.left + 14 : minX()
    const hi = r ? r.right - 14 : maxX()
    if (hi <= lo) return null
    const pies = r ? r.top : suelo()
    const xs = [preferido ?? azar(lo, hi), ...Array.from({ length: 6 }, () => azar(lo, hi))]
    return xs.map((x) => clamp(x, lo, hi)).find((x) => zonaLibre(x, pies, deShow)) ?? null
  }

  /* ---------- utilidades ---------- */
  const resorte = (k: 'giro' | 'sqy' | 'inclina' | 'ladeo' | 'antena' | 'brazoI' | 'brazoD', meta: number, kk: number, d: number, dt: number) => {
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
    if (reducir()) return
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
  const golpe = (a: number) => { P.sqyV -= a * 18 * ELASTICIDAD }
  const saltar = (vy: number, vx = 0) => { if (reducir()) return; P.vy = vy; P.vx = vx; P.surf = null; P.enSuelo = false; P.percha = null; golpe(-.3) }

  function expresion(e: Expresion) {
    P.expr = e
    partes.boca?.setAttribute('d', BOCAS[e])
    mascota.style.setProperty('--mascota-animo', ANIMO[e])
  }

  /** Una partícula que sale de un punto del dibujo (unidades de Bit) y se va volando. */
  function vuela(texto: string, color: string, tam: number, [x, y]: [number, number], [dx, dy]: [number, number], ms: number, fin = 1, giro = 0) {
    const k = U * escala()
    efecto(texto ? 'vuela' : 'vuela bolita', P.x + x * k, P.y + y * k, texto, {
      color, 'font-size': `${tam * k}px`, '--dx': `${dx * k}px`, '--dy': `${dy * k}px`, '--fin': String(fin), '--giro': `${giro}deg`, '--ms': `${ms}ms`,
    })
  }
  const veces = (n: number, fn: () => void, cadaMs = 0) => { for (let i = 0; i < n; i++) if (cadaMs) despues(i * cadaMs, fn); else fn() }
  const AGUA = '#6db8ea'
  const HUMO = 'color-mix(in srgb, var(--color-text-muted) 45%, transparent)'
  const EFECTOS: Record<Efecto, () => void> = {
    chispas, polvo, corazones,
    nota: () => vuela(Math.random() < .5 ? '♪' : '♫', 'var(--color-accent-gold)', 13, [Math.random() < .5 ? 24 : -24, -54], [azar(-10, 10), -30], 1300, 1, azar(-25, 25)),
    polvito: () => veces(3, () => vuela('', 'var(--color-border)', 5, [azar(-16, 16), -2], [azar(-14, 14), azar(-8, -2)], 450, .2)),
    tuercas: () => veces(4, () => vuela('⬢', '#b9812a', 8, [0, -42], [azar(18, 50), azar(-8, 40)], 900, 1, 360)),
    humo: () => veces(4, () => vuela('', HUMO, 8, [azar(-4, 12), -42], [azar(6, 26), azar(-26, -8)], 800, 1.8), 60),
    humito: () => vuela('', HUMO, 7, [azar(-14, 14), -46], [azar(-20, 20), azar(-4, 18)], 600, 1.6),
    gota: () => vuela('', AGUA, 4, [Math.random() < .5 ? -20 : 20, -54], [azar(-8, 8), -14], 600, .6),
    gotas: () => veces(5, () => vuela('', AGUA, 4, [azar(-20, 20), -60], [azar(-26, 26), azar(-20, 6)], 650, .6)),
    lagrima: () => { for (const l of [-1, 1]) vuela('', AGUA, 4.5, [l * 9, -50], [l * azar(10, 24), 48], 620, .8) },
    pop: () => veces(9, () => vuela('', '#ff7d9c', 5, [0, -42], [azar(-36, 36), azar(-30, 26)], 550, .4)),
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
    for (const [etiqueta, valor, primario, enMenu] of botones) {
      const b = document.createElement('button')
      b.type = 'button'
      if (enMenu) {
        b.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${enMenu.icono}</svg>` // SVG fijo propio
        b.title = enMenu.largo
        b.append(etiqueta)
      } else {
        b.className = primario ? 'btn-primary' : 'btn-secondary'
        b.textContent = etiqueta
      }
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

  /* ---------- el dibujo ---------- */
  function cargarDibujo() {
    raiz.innerHTML = `<g class="p-todo"><g class="p-atras"></g>${BIT_SVG}<g class="p-delante"></g></g>` // SVG estático propio, nunca texto del usuario
    for (const n of ['todo', 'pieI', 'pieD', 'cuerpo', 'brazoI', 'brazoD', 'cabeza', 'antena', 'pupilas', 'parpados', 'boca', 'atras', 'delante']) {
      partes[n] = raiz.querySelector<SVGElement>(`.p-${n}`)
    }
    const grupo = (padre: SVGElement | null, antes: SVGElement | null = null) => {
      const g = document.createElementNS('http://www.w3.org/2000/svg', 'g')
      padre?.insertBefore(g, antes)
      return g
    }
    partes.cara = grupo(partes.cabeza)
    ranuras = { B: partes.atras!, F: partes.delante!, C: grupo(partes.cuerpo, partes.cabeza), H: grupo(partes.cabeza), D: grupo(partes.brazoD) }
    partes.boca?.setAttribute('stroke', 'var(--mascota-brillo)')
    expresion(P.expr)
  }

  /* ---------- números cómicos (emotes.ts) ---------- */
  function empezarShow(e: Emote) {
    terminarShow()
    show = { e, s: 0, fx: [...(e.fx ?? [])].sort((a, b) => a[0] - b[0]), resto: null, cara: '', boca: '', animo: '' }
    for (const [k, svg] of Object.entries(e.x ?? {})) ranuras[k].innerHTML = svg
    if (e.al) partes.cuerpo?.append(partes.brazoI!, partes.brazoD!)
    P.mira = 1 // de frente: las caras tienen derecha e izquierda
  }
  /** Lo interrumpieron: se arma en un cuarto de segundo, desde donde esté. */
  function cortarShow() { if (show && show.resto === null) show.resto = CORTE_S }
  function terminarShow() {
    if (!show) return
    show = null
    for (const r of Object.values(ranuras)) r.replaceChildren()
    for (const b of [partes.brazoI, partes.brazoD]) if (b) partes.cuerpo?.insertBefore(b, ranuras.C)
    partes.cara?.replaceChildren()
    for (const n of ['pupilas', 'parpados', 'boca']) partes[n]!.style.display = ''
    expresion(P.expr)
  }
  /** Avanza el número y devuelve su pose con su peso (1 = manda él, 0 = la postura normal). */
  function avanzarShow(dt: number): { pose: Pose; w: number } {
    if (!show) return { pose: {}, w: 0 }
    if (show.resto !== null) {
      show.resto -= dt
      if (show.resto <= 0) { terminarShow(); return { pose: {}, w: 0 } }
      return { pose: show.e.p(show.s), w: show.resto / CORTE_S }
    }
    show.s += dt
    const { e, s } = show
    if (s >= e.t) { terminarShow(); return { pose: {}, w: 0 } }
    while (show.fx.length && show.fx[0][0] <= s) EFECTOS[show.fx.shift()![1]]()
    return { pose: e.p(s), w: e.ya ? 1 : Math.min(1, s / CORTE_S, (e.t - s) / CORTE_S) }
  }
  /** Lo que la pose suma a una parte. Los brazos van aparte: su giro reemplaza al normal. */
  function mueve(k: ParteId, p: Parte | undefined, w: number, r = p?.r ?? 0): string {
    if (!p || w <= 0) return ''
    const [px, py] = (p.c ? CENTRO : PIVOTE)[k]
    const giro = w < 1 ? corto(r) * w : r
    return ` translate(${(p.x ?? 0) * w} ${(p.y ?? 0) * w}) rotate(${giro} ${px} ${py}) translate(${px} ${py}) scale(${1 + ((p.sx ?? 1) - 1) * w} ${1 + ((p.sy ?? 1) - 1) * w}) translate(${-px} ${-py})`
  }
  function dibujarShow(pose: Pose, w: number) {
    if (!show) return
    const { e } = show
    for (const n of ['x1', 'x2', 'x3'] as const) {
      const p = pose[n] ?? {}
      const el = raiz.querySelector<SVGElement>(`.${n}`)
      if (!el) continue
      const { px = 0, py = 0, op: opaco = 1 } = p
      el.setAttribute('transform', `translate(${p.x ?? 0} ${p.y ?? 0}) rotate(${p.r ?? 0} ${px} ${py}) translate(${px} ${py}) scale(${p.sx ?? 1} ${p.sy ?? 1}) translate(${-px} ${-py})`)
      el.style.opacity = String(opaco * (show.resto === null ? 1 : w))
      el.style.display = opaco > .01 ? '' : 'none'
    }
    const manda = w > .5
    const cara = (manda && pose.cara) || ''
    if (cara !== show.cara) {
      show.cara = cara
      partes.cara!.innerHTML = CARAS[cara] ?? ''
      for (const n of ['pupilas', 'parpados', 'boca']) partes[n]!.style.display = cara ? 'none' : ''
    }
    const gesto = e.boca ?? e.expr ?? 'neutral'
    const boca = manda ? (pose.boca ?? gesto) : P.expr
    if (boca !== show.boca) { show.boca = boca; partes.boca?.setAttribute('d', BOCAS[boca]) }
    const animo = manda ? pose.an ?? e.an ?? ANIMO[e.expr ?? (gesto === 'plana' ? 'neutral' : gesto)] : ANIMO[P.expr]
    if (animo !== show.animo) { show.animo = animo; mascota.style.setProperty('--mascota-animo', animo) }
  }

  /* ---------- física ---------- */
  function irA(x: number, el: Element | null, id: number, rapido = false): Promise<void> {
    const destino = el && perchaValida(el) ? el : null
    x = clamp(x, minX(), maxX())
    if (reducir()) {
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
    P.fase += vel * dt * .09
    if (!P.arrastrando) {
      if (Math.abs(P.vx) > 25) P.mira = Math.sign(P.vx)
      else if (P.miraA !== null) P.mira = Math.sign(P.miraA - P.x) || P.mira
    }
    resorte('giro', P.mira, 260, 24, dt)

    let sq = 1
    if (P.agachada > 0) sq = .72
    else if (aire) sq = 1 + clamp(Math.abs(P.vy) / 4500, 0, .16)
    else if (P.pose === 'estira') sq = 1.14
    else if (P.pose === 'sienta') sq = .88
    resorte('sqy', 1 + (sq - 1) * ELASTICIDAD, 320, 11, dt)
    const sqy = P.sqy
    const sqx = 1 + (1 - sqy) * .9

    const inclinaMeta = P.arrastrando ? clamp(-P.arrVX / 22, -40, 40) : aire ? clamp(P.vx / 35, -18, 18) : clamp(P.vx / 24, -10, 10)
    resorte('inclina', inclinaMeta, P.arrastrando ? 70 : 150, P.arrastrando ? 4 : 10, dt)
    const ladeoMeta = P.expr === 'curiosa' ? 14 : P.expr === 'preocupada' ? -9 : P.expr === 'feliz' ? Math.sin(P.t * 7) * 6 : 0
    resorte('ladeo', ladeoMeta, 150, 10, dt)
    P.tic -= dt
    if (P.tic <= 0) { P.antenaV += azar(-350, 350); P.tic = azar(2.5, 6) }
    resorte('antena', -P.inclina * 1.4 - (aire ? P.vy * .012 : 0), 170, 6, dt)

    let bI = 8
    let bD = -8
    if (P.brazos === 'senala' && P.senala) {
      const lado = Math.sign(P.giro) || 1
      const [sx, sy] = PIVOTE.D
      const lx = ((P.senala.x - P.x) / (U * escala())) * lado - sx
      const ly = (P.senala.y - P.y) / (U * escala()) - sy
      bD = (Math.atan2(-lx, ly) * 180) / Math.PI
      bI = 20 + Math.sin(P.t * 3) * 4
    } else if (P.brazos === 'arriba' || P.arrastrando) { bI = 150 + Math.sin(P.t * 18) * 12; bD = -bI }
    else if (P.brazos === 'saluda') { bI = 10; bD = -135 + Math.sin(P.t * 14) * 28 }
    else if (P.brazos === 'rasca') { bI = 10; bD = -165 + Math.sin(P.t * 24) * 12 }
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
    let parpado = P.expr === 'feliz' ? .35 : 0
    if (P.parpadeoT >= 0) {
      P.parpadeoT += dt
      parpado = Math.max(parpado, Math.sin(Math.min(1, P.parpadeoT / .17) * Math.PI))
      if (P.parpadeoT > .17) P.parpadeoT = -1
    }
    P.parpado += (parpado - P.parpado) * Math.min(1, dt * 30)
    const temblorX = P.temblor > 0 ? Math.sin(P.t * 70) * 2.2 * P.temblor : 0
    P.temblor = Math.max(0, P.temblor - dt * 1.4)

    /* --- dibujar: la postura normal y, encima, el número en curso --- */
    const { pose, w } = avanzarShow(dt)
    const s = escala()
    const piso = P.surf ?? (P.meta ? yDe(P.meta.el) : suelo())
    const alto = Math.max(0, piso - P.y - (pose.R?.y ?? 0) * w * U)
    const ks = clamp(1 - alto / 260, .35, 1)
    sombra.setAttribute('transform', `translate(${(pose.R?.x ?? 0) * w} ${(piso - P.y) / (U * s)}) scale(${ks * sqx} ${ks})`)
    const pivote = P.arrastrando ? -46 : P.vuelta ? -28 : 0
    raiz.setAttribute('transform', `translate(${temblorX} 0) rotate(${P.inclina + P.vuelta * (Math.sign(P.giro) || 1)} 0 ${pivote}) scale(${P.giro * sqx} ${sqy})`)
    const respira = 1 + .022 * Math.sin(P.t * 2.6)
    const fA = Math.sin(P.fase)
    const fB = Math.sin(P.fase + Math.PI)
    const bamboleo = -Math.abs(fA) * 2.4 * mv
    const poner = (k: ParteId, base: string) => partes[k === 'R' ? 'todo' : PARTES[k]]?.setAttribute('transform', base + mueve(k, pose[k], w))
    const brazo = (k: 'I' | 'D', a: number) => {
      const p = pose[k]
      const r = p?.r ?? a
      partes[PARTES[k]]?.setAttribute('transform', p && w > 0 ? mueve(k, p, 1, w < 1 ? a + corto(r - a) * w : r) : `rotate(${a} ${PIVOTE[k].join(' ')})`)
    }
    poner('R', '')
    poner('C', `translate(0 ${bamboleo}) scale(1 ${respira})`)
    poner('H', `rotate(${P.ladeo} ${PIVOTE.H.join(' ')})`)
    poner('A', `rotate(${P.antena} ${PIVOTE.A.join(' ')})`)
    brazo('I', P.brazoI)
    brazo('D', P.brazoD)
    const pieY = (a: number) => (aire ? -2 : -Math.max(0, a) * 5 * mv)
    poner('i', `translate(${aire ? -2 : Math.cos(P.fase) * 3 * mv} ${pieY(fA)})`)
    poner('d', `translate(${aire ? 2 : Math.cos(P.fase + Math.PI) * 3 * mv} ${pieY(fB)})`)
    const mezcla = (normal: number, deShow: number | undefined) => normal + ((deShow ?? normal) - normal) * w
    partes.pupilas?.setAttribute('transform', `translate(${mezcla(P.pupX, pose.o && (pose.o.x ?? 0))} ${mezcla(P.pupY, pose.o && (pose.o.y ?? 0))})`)
    partes.parpados?.setAttribute('transform', `translate(0 ${OJO_ARRIBA}) scale(1 ${Math.max(.001, P.parpado, (pose.par ?? 0) * w)}) translate(0 ${-OJO_ARRIBA})`)
    dibujarShow(pose, w)
    mascota.style.transform = `translate(${P.x - 33 * s}px, ${P.y - 66 * s}px) scale(${s})`

    if (!globo.hidden) {
      if (ahora > globoHasta) callar()
      else {
        const gw = globo.offsetWidth
        const gh = globo.offsetHeight
        let gy = P.y - 74 * s * sqy - gh
        if (gy < techo() - 66 * s + 4) {
          // sin lugar arriba: debajo de lo que señala, nunca encima de ello
          const o = P.objetivo ? rect(P.objetivo) : null
          gy = o && o.bottom + 8 + gh <= window.innerHeight - 8 ? o.bottom + 8 : P.y + 8
        }
        globo.style.left = `${clamp(P.x - gw / 2, 8, window.innerWidth - gw - 8)}px`
        globo.style.top = `${clamp(gy, 8, window.innerHeight - gh - 8)}px`
      }
    }
    insignia.style.transform = `translate(${P.x + 14 * s}px, ${P.y - 74 * s}px)`
    insignia.style.visibility = globo.hidden && !show ? 'visible' : 'hidden'
  }

  /* ---------- comportamiento ---------- */
  function actuar(fn: (id: number) => Promise<unknown>) {
    const id = ++turno
    cortarShow()
    P.meta = null; P.brazos = 'quieta'; P.senala = null; P.pose = null; P.miraA = null; P.objetivo = null
    if (globo.classList.contains('pregunta')) callar()
    fn(id).catch((err: unknown) => {
      // "cancelada" = la reemplazó una acción más nueva; cualquier otra cosa se avisa y la mascota queda quieta
      if (!(err instanceof Error && err.message === 'cancelada')) console.warn('[mascota]', err)
    })
  }
  const enReposo = () => actuar(vida)

  /** La persona escribe en un campo o se está guardando algo: ni pasea ni actúa. */
  const quieta = () => performance.now() - tecleoEn < ESCRIBE_MS || op.guardando()
  const puedeShow = () => !quieta() && performance.now() - P.actividad > SHOW_TRAS_MS && !document.hidden && !P.oculta

  async function actuacion(id: number) {
    proximoShow = performance.now() + SHOW_TRAS_MS // si no hay sitio, se vuelve a mirar más tarde
    if (!zonaLibre(P.x, P.y, true)) {
      const lugares: (Element | null)[] = [P.percha, null, ...perchas().slice(0, 8)]
      const el = lugares.find((l) => sitioLibre(l, undefined, true) !== null)
      const x = el === undefined ? null : sitioLibre(el, P.x, true)
      if (el === undefined || x === null) return
      await irA(x, el, id)
      await esperar(.6, id) // que se quede quieta del todo
      if (!puedeShow() || !zonaLibre(P.x, P.y, true)) return
    }
    if (!bolsa.length) bolsa = [...EMOTES].sort(() => Math.random() - .5)
    const e = bolsa.pop()!
    empezarShow(e)
    await esperar(e.t, id)
    proximoShow = performance.now() + azar(60_000, 120_000) * (celular ? 2 : 1)
  }

  async function vida(id: number) {
    P.ocupada = false
    if (P.expr !== 'neutral') expresion('neutral')
    for (;;) {
      await esperar(azar(1, 2.6), id)
      if (reducir() || quieta()) continue
      const ahora = performance.now()
      if (ahora > proximoShow && puedeShow()) { await actuacion(id); continue }
      if (show || ahora - P.actividad > QUIETA_TRAS_MS) continue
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
      h.elemento.scrollIntoView({ block: 'center', behavior: reducir() ? 'auto' : 'smooth' })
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
      h.elemento.scrollIntoView({ block: 'center', behavior: reducir() ? 'auto' : 'smooth' })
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

  /** Bot de texto: navega y señala en orden. Mientras guía, la revisión automática de cada pantalla
   * espera (si no, al navegar cancelaría el resto de la guía). */
  async function guiar(id: number, acciones: AccionMascota[]) {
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
          el.scrollIntoView({ block: 'center', behavior: reducir() ? 'auto' : 'smooth' })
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

  async function menu(id: number) {
    P.ocupada = true
    const n = insignia.hidden ? 0 : Number(insignia.textContent)
    const opciones: [keyof typeof ICONOS, string, string][] = [
      ['revisar', n ? `Revisar (${n})` : 'Revisar', 'Revisar esta pantalla'], ['chat', 'Escríbeme', 'Escríbeme'], ['ocultar', 'Ocultar', 'Ocultar'],
    ]
    preguntar('', '', null, opciones.map(([valor, corto, largo]): Boton => [corto, valor, false, { icono: ICONOS[valor], largo }]))
    globo.classList.add('mascota-menu')
    const v = await elegir(id, 12)
    callar()
    if (v === 'chat') { op.abrirChat(); return enReposo() }
    if (v === 'revisar') return actuar((i) => ronda(i, false))
    if (v === 'ocultar') { op.alOcultar(); return }
    enReposo()
  }

  /* ---------- lo que hace el usuario (solo se escucha, nunca se bloquea) ---------- */
  function actividad() { P.actividad = performance.now() }
  /** Un toque, una tecla o la página que se mueve: el número se corta. El mouse que solo pasa lejos, no. */
  function interrumpe() { actividad(); cortarShow() }
  function alTeclear(e: KeyboardEvent) {
    interrumpe()
    if (!(e.target instanceof Element) || !e.target.closest(CAMPOS)) return
    tecleoEn = performance.now()
    if (P.meta && !P.ocupada) enReposo() // iba de paseo: se queda donde está
  }
  function alMoverPuntero(e: PointerEvent) {
    const p = { x: e.clientX, y: e.clientY }
    const ahora = performance.now()
    if (P.puntero) P.punteroVel = Math.hypot(p.x - P.puntero.x, p.y - P.puntero.y) / Math.max(.008, (ahora - P.punteroEn) / 1000)
    P.puntero = p; P.punteroEn = ahora
    actividad()
    const cerca = Math.hypot(p.x - P.x, p.y - (P.y - 30)) < 62
    if (cerca) cortarShow()
    if (e.pointerType === 'mouse' && cerca && P.punteroVel > 1100 && !P.ocupada && !P.arrastrando && P.surf !== null && !reducir()) {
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
    interrumpe()
    P.mirar = { x: e.clientX, y: e.clientY }
    P.mirarHasta = performance.now() + 1500
  }

  let toque: { x: number; y: number; lx: number; ly: number; lt: number; arrastre: boolean } | null = null
  function alBajar(e: PointerEvent) {
    interrumpe()
    mascota.setPointerCapture(e.pointerId)
    toque = { x: e.clientX, y: e.clientY, lx: e.clientX, ly: e.clientY, lt: performance.now(), arrastre: false }
  }
  function alArrastrar(e: PointerEvent) {
    if (!toque) return
    if (!toque.arrastre && Math.hypot(e.clientX - toque.x, e.clientY - toque.y) > 6) {
      toque.arrastre = true
      turno++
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
      if (reducir()) { P.vx = 0; P.vy = 0 }
      decir(Math.abs(P.vx) + Math.abs(P.vy) > 700 ? '¡wiiiii!' : '¡uf!', 1.2)
      actuar(async (id) => { await esperar(1.6, id); enReposo() })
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
        if (oculta) { callar(); terminarShow(); insignia.style.visibility = 'hidden' }
      }
      if (!document.hidden && !oculta) {
        fisica(dt)
        animar(dt, ahora)
        if (show && (op.guardando() || reducir())) cortarShow()
        // cada segundo, quieta: ¿tapa algo? (la página pudo moverse debajo de ella)
        if (ahora > revisarSitioEn && !P.arrastrando && !P.meta && P.surf !== null && Math.abs(P.vx) < 5) {
          revisarSitioEn = ahora + 1000
          if (show && !zonaLibre(P.x, P.y, true)) cortarShow()
          const libre = zonaLibre(P.x, P.y)
          if (libre) mascota.classList.remove('transparente')
          else if (!P.ocupada) actuar(reubicar)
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
    window.removeEventListener('pointerdown', interrumpe, true)
    window.removeEventListener('scroll', interrumpe, true)
    window.removeEventListener('keydown', alTeclear)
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
  cargarDibujo()
  P.x = Math.min(window.innerWidth - 60, 120)
  P.y = suelo()
  P.surf = suelo()
  P.enSuelo = true
  window.addEventListener('pointermove', alMoverPuntero, { passive: true })
  window.addEventListener('click', alHacerClic, { capture: true, passive: true })
  window.addEventListener('pointerdown', interrumpe, { capture: true, passive: true })
  window.addEventListener('scroll', interrumpe, { capture: true, passive: true })
  window.addEventListener('keydown', alTeclear, { passive: true })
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
    destruir,
  }
}
