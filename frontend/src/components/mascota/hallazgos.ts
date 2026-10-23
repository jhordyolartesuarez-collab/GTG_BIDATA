/** Qué le "duele" a la pantalla que el usuario está viendo (docs/MASCOTA.md).
 *
 * La mascota NO decide qué es un error: solo junta lo que la propia interfaz
 * ya marca como tal, así cada rol ve lo suyo (cada uno ve sus pantallas) y
 * ninguna regla de negocio (AVANCE, VIGENTE, FT.WEB, pendientes) se repite aquí.
 *   1. `data-mascota-aviso` (+ `data-mascota-gravedad`, `data-mascota-detalle`):
 *      aviso que una pantalla declara a propósito, con cifras del backend.
 *   2. `[role="alert"]` dentro del contenido: un error que la pantalla ya muestra.
 *   3. `[aria-invalid="true"]`: un campo que la pantalla ya marcó como inválido.
 * Función pura sobre el DOM: sin red, sin estado, sin escribir nada. */

export type Gravedad = 'alta' | 'media' | 'baja'

export interface Hallazgo {
  clave: string
  gravedad: Gravedad
  titulo: string
  texto: string
  elemento: HTMLElement
}

const ORDEN: Gravedad[] = ['alta', 'media', 'baja']
const MAX_TEXTO = 220

const limpio = (s: string | null | undefined) => {
  const t = (s ?? '').replace(/\s+/g, ' ').trim()
  return t.length > MAX_TEXTO ? `${t.slice(0, MAX_TEXTO - 1)}…` : t
}

/** `checkVisibility` existe en los navegadores actuales; sin él (jsdom) se asume visible. */
const visible = (el: HTMLElement) =>
  !el.closest('[hidden]') && (typeof el.checkVisibility !== 'function' || el.checkVisibility())

function etiquetaDe(el: HTMLElement): string {
  const campo = el as HTMLInputElement
  return limpio(
    el.getAttribute('aria-label') ?? campo.labels?.[0]?.textContent ?? campo.placeholder ?? campo.name ?? '',
  )
}

export function recolectarHallazgos(raiz: ParentNode = document): Hallazgo[] {
  const vistos = new Set<HTMLElement>()
  const hallazgos: Hallazgo[] = []
  const agregar = (el: HTMLElement, gravedad: Gravedad, titulo: string, texto: string) => {
    if (vistos.has(el) || el.closest('.mascota-capa') || !visible(el)) return
    vistos.add(el)
    hallazgos.push({ clave: `${gravedad}|${titulo}|${texto}`, gravedad, titulo, texto, elemento: el })
  }

  raiz.querySelectorAll<HTMLElement>('[data-mascota-aviso]').forEach((el) => {
    const g = el.dataset.mascotaGravedad
    agregar(el, g === 'alta' || g === 'baja' ? g : 'media', limpio(el.dataset.mascotaAviso), limpio(el.dataset.mascotaDetalle))
  })
  raiz.querySelectorAll<HTMLElement>('#contenido [role="alert"]').forEach((el) => {
    const texto = limpio(el.textContent)
    if (texto) agregar(el, 'alta', 'Esta pantalla muestra un error', texto)
  })
  raiz.querySelectorAll<HTMLElement>('#contenido [aria-invalid="true"]').forEach((el) => {
    const etiqueta = etiquetaDe(el)
    agregar(el, 'media', 'Hay un dato que no es válido', etiqueta ? `Revisa «${etiqueta}».` : 'Revisa el campo marcado.')
  })

  return hallazgos.sort((a, b) => ORDEN.indexOf(a.gravedad) - ORDEN.indexOf(b.gravedad))
}
