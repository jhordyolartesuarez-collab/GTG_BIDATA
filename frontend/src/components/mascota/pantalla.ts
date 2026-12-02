/** Ojos y manos de la mascota (docs/MASCOTA.md): encuentra un elemento por su texto visible para señalarlo,
 * lee la pantalla, escribe en campos y pulsa lo que no es final. Nunca mira ni toca la propia mascota ni su chat. */
import { marcarGestoDeMascota } from '../../api/client'
import { recolectarHallazgos } from './hallazgos'


export const normalizar = (s: string | null | undefined) =>
  (s ?? '').normalize('NFD').replace(/\p{M}/gu, '').replace(/\s+/g, ' ').trim().toLowerCase()

const visible = (el: Element) =>
  !el.closest('.mascota-capa, [hidden]') && (typeof el.checkVisibility !== 'function' || el.checkVisibility())

const textoDe = (el: Element) => (el.getAttribute('aria-label') || el.textContent || '').replace(/\s+/g, ' ').trim()

function etiquetaDeCampo(el: Element): string {
  const campo = el as HTMLInputElement
  return (campo.labels?.[0]?.textContent || el.getAttribute('aria-label') || campo.placeholder || campo.name || '')
    .replace(/\s+/g, ' ')
    .trim()
}

const PULSABLES = 'button, a[href], [role="tab"], [role="button"], summary'
const CAMPOS = 'input:not([type="hidden"]):not([type="password"]), textarea, select'

/** Cualquier cosa visible con ese texto: botón, encabezado, celda, aviso, campo. Primero la
 * coincidencia exacta; si no, la más corta que lo contenga (la más específica). */
export function buscarElemento(texto: string): HTMLElement | null {
  const b = normalizar(texto)
  if (!b) return null
  const candidatos = [
    ...document.querySelectorAll<HTMLElement>(
      `${PULSABLES}, h1, h2, h3, h4, label, th, td, li, p, [role="alert"], [data-mascota-aviso], .card-surface, ${CAMPOS}`,
    ),
  ].filter(visible)
  const texto_ = (el: HTMLElement) => (el.matches(CAMPOS) ? etiquetaDeCampo(el) : el.dataset.mascotaAviso || textoDe(el))
  return (
    candidatos.find((el) => normalizar(texto_(el)) === b) ??
    candidatos.filter((el) => normalizar(texto_(el)).includes(b)).sort((x, y) => texto_(x).length - texto_(y).length)[0] ??
    null
  )
}

// --- Manos (fase 6): leer la pantalla, escribir en un campo y pulsar lo que no es final ------------------------

/** Botones que la mascota nunca pulsa: los toca la persona (CLAUDE.md §1). Aunque se colara uno, el candado de
 * `api/client.ts` no deja salir ninguna escritura justo después de un gesto de la mascota. */
const FINALES = /\b(guarda|guardar|envia|enviar|aprueba|aprobar|rechaza|rechazar|elimina|eliminar|borra|borrar|anula|anular|confirma|confirmar|inicia|iniciar|aplica|aplicar|entrega|entregar|cerrar caso|descarta|descartar|restaura|restaurar|libera|liberar|revoca|revocar|sube|subir|importa|importar|publica|publicar|limpia|limpiar|reintenta|reintentar|procesa|procesar|genera|generar|reemplaza|reemplazar|concilia|conciliar|vacia|vaciar|cancela|cancelar|sin observaciones|observacion|activar|desactivar|otorgar|dar permiso|quitar permiso|cambiar rol)\b/

const unicos = (xs: string[], max: number) => [...new Set(xs.filter(Boolean))].slice(0, max)

/** Lo más específico que coincide: primero exacto, si no el texto más corto que lo contenga. */
function elegir<T extends HTMLElement>(candidatos: T[], texto: (el: T) => string, buscado: string): T | null {
  const b = normalizar(buscado)
  if (!b) return null
  return candidatos.find((el) => normalizar(texto(el)) === b)
    ?? candidatos.filter((el) => normalizar(texto(el)).includes(b)).sort((x, y) => texto(x).length - texto(y).length)[0]
    ?? null
}

type Campo = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement

export function leerPantalla() {
  // La lista de usuarios no viaja a Google (docs/MASCOTA.md): ni por la API ni leyendo la pantalla.
  if (location.pathname === '/chats') return { ruta: '/chats', titulo: 'Chats', texto: 'Esta pantalla no se lee: las conversaciones son privadas.' }
  if (location.pathname === '/usuarios') return { ruta: '/usuarios', titulo: 'Usuarios', texto: 'Esta pantalla no se lee: los datos de los usuarios son privados.' }
  const contenido = (document.querySelector('#contenido') ?? document.body) as HTMLElement
  const campos = [...document.querySelectorAll<Campo>(CAMPOS)].filter(visible).slice(0, 40).map((el) => {
    const campo = etiquetaDeCampo(el) || '(sin etiqueta)'
    if (el instanceof HTMLSelectElement) {
      return { campo, tipo: 'lista', valor: el.selectedOptions[0]?.text ?? '', opciones: [...el.options].slice(0, 20).map((o) => o.text) }
    }
    if (el instanceof HTMLInputElement && (el.type === 'checkbox' || el.type === 'radio')) return { campo, tipo: el.type, valor: el.checked ? 'sí' : 'no' }
    return { campo, tipo: el instanceof HTMLInputElement ? el.type : 'texto largo', valor: el.value.slice(0, 200), ...(el.disabled || el.readOnly ? { solo_lectura: true } : {}) }
  })
  const botones = [...document.querySelectorAll<HTMLElement>(PULSABLES)].filter(visible)
    .map((el) => `${textoDe(el)}${(el as HTMLButtonElement).disabled ? ' (desactivado)' : ''}`)
  return {
    ruta: `${location.pathname}${location.search}`,
    titulo: contenido.querySelector('h1')?.textContent?.trim() || document.title,
    avisos: recolectarHallazgos().slice(0, 15).map((h) => `${h.titulo}${h.texto ? `: ${h.texto}` : ''}`),
    campos,
    botones: unicos(botones, 80),
    texto: (contenido.innerText ?? contenido.textContent ?? '').replace(/\n{3,}/g, '\n\n').slice(0, 4000),
  }
}

/** Valor como si se tipeara: React solo se entera con el setter nativo y los eventos. */
function asignar(el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, valor: string) {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value')?.set?.call(el, valor)
  el.dispatchEvent(new Event('input', { bubbles: true }))
  el.dispatchEvent(new Event('change', { bubbles: true }))
}

/** Lo que la mascota cambió en un campo, para poder deshacerlo (fase 7A). */
export interface Escrito { el: Campo; nombre: string; antes: string; despues: string }

const esMarca = (el: Campo): el is HTMLInputElement => el instanceof HTMLInputElement && (el.type === 'checkbox' || el.type === 'radio')
const valorDe = (el: Campo) => (esMarca(el) ? (el.checked ? 'sí' : 'no') : el.value)

/** Escribe en un campo por su etiqueta. Nunca guarda: queda escrito para que la persona revise.
 * `alEscribir` recibe cada cambio real (con su valor anterior) para poder deshacerlo. */
export function escribirEnCampo(etiqueta: string, valor: string, alEscribir?: (e: Escrito) => void): string {
  const campos = [...document.querySelectorAll<Campo>(CAMPOS)].filter(visible)
  const el = elegir(campos, etiquetaDeCampo, etiqueta)
  if (!el) return `No encontré el campo «${etiqueta}» en la pantalla.`
  const nombre = etiquetaDeCampo(el)
  if (el.disabled || (!(el instanceof HTMLSelectElement) && el.readOnly)) return `«${nombre}» no se puede editar aquí.`
  marcarGestoDeMascota()
  const antes = valorDe(el)
  // ponytail: un radio no se anota; desmarcarlo no devuelve el que estaba marcado (habría que recordar el grupo).
  const anotar = () => { if (el.type !== 'radio' && valorDe(el) !== antes) alEscribir?.({ el, nombre, antes, despues: valorDe(el) }) }
  if (el instanceof HTMLSelectElement) {
    const op = elegir([...el.options], (o) => o.text, valor) ?? [...el.options].find((o) => o.value === valor)
    if (!op) return `«${nombre}» no tiene la opción «${valor}». Tiene: ${[...el.options].map((o) => o.text).join(', ')}.`
    asignar(el, op.value)
    anotar()
    return `Elegí «${op.text}» en «${nombre}».`
  }
  if (esMarca(el)) {
    const quiere = !/^(no|false|0|desmarcar|quitar)$/i.test(normalizar(valor))
    if (el.checked !== quiere) el.click()
    anotar()
    return `${quiere ? 'Marqué' : 'Desmarqué'} «${nombre}».`
  }
  if (el instanceof HTMLInputElement && el.type === 'file') return 'Los archivos los eliges tú.'
  asignar(el, valor)
  anotar()
  return `Escribí «${valor}» en «${nombre}».`
}

/** Devuelve cada campo a como estaba, del último cambio al primero. No toca un campo que ya no está en pantalla
 * ni uno que la persona cambió después (manda lo suyo). Tampoco guarda: rige el mismo candado que al escribir. */
export function deshacerEscritos(escritos: Escrito[]): string {
  const hechos: string[] = []
  const saltados: string[] = []
  for (const e of [...escritos].reverse()) {
    if (!e.el.isConnected) { saltados.push(`«${e.nombre}» (ya no está en pantalla)`); continue }
    if (valorDe(e.el) !== e.despues) { saltados.push(`«${e.nombre}» (lo cambiaste después)`); continue }
    marcarGestoDeMascota()
    if (esMarca(e.el)) e.el.click()
    else asignar(e.el, e.antes)
    hechos.push(`«${e.nombre}»`)
  }
  const dicho = [
    hechos.length ? `Dejé como estaba: ${unicos(hechos, 40).join(', ')}.` : '',
    saltados.length ? `No toqué ${unicos(saltados, 40).join(', ')}.` : '',
  ].filter(Boolean).join(' ')
  return dicho || 'No había nada que deshacer.'
}

/** Pulsa un botón, pestaña o enlace interno por su texto, salvo los finales. */
export function pulsar(texto: string): string {
  const el = elegir([...document.querySelectorAll<HTMLElement>(PULSABLES)].filter(visible), textoDe, texto)
  if (!el) return `No encontré «${texto}» para pulsar.`
  const nombre = textoDe(el)
  if (FINALES.test(normalizar(nombre))) return `«${nombre}» es un botón final: lo toca la persona. Señálaselo.`
  const href = el.getAttribute('href')
  if (el.matches('a[download]') || (href && !href.startsWith('/')) || href?.startsWith('/api/')) return `«${nombre}» abre un archivo o sitio externo: lo abre la persona.`
  if ((el as HTMLButtonElement).disabled || el.getAttribute('aria-disabled') === 'true') return `«${nombre}» está desactivado.`
  marcarGestoDeMascota()
  el.click()
  return `Pulsé «${nombre}».`
}
