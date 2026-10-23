/** Ojos de la mascota en el modo Claude (docs/MASCOTA.md): qué ve el usuario
 * (para mandárselo a Claude como datos) y cómo encontrar un elemento por su
 * texto visible para señalarlo. Solo lee la página; nunca mira dentro de la
 * propia mascota ni de su chat. */
import { recolectarHallazgos } from './hallazgos'
import type { PantallaActual } from '../../api/mascotaClaude'

const CORTO = 120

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

const unicos = (xs: string[], max: number) => [...new Set(xs.filter(Boolean).map((x) => x.slice(0, CORTO)))].slice(0, max)

export function capturarPantalla(ruta: string): PantallaActual {
  const h1 = document.querySelector('#contenido h1')?.textContent?.trim()
  return {
    ruta,
    titulo: (h1 || document.title || '').slice(0, 200),
    avisos: recolectarHallazgos().slice(0, 20).map((h) => `${h.titulo}${h.texto ? `: ${h.texto}` : ''}`.slice(0, 300)),
    botones: unicos([...document.querySelectorAll(PULSABLES)].filter(visible).map(textoDe), 80),
    campos: unicos([...document.querySelectorAll(CAMPOS)].filter(visible).map(etiquetaDeCampo), 40),
  }
}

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
