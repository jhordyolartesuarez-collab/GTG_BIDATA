// Guía del escáner de Manual: de lo que ve la cámara (las 4 esquinas de la hoja y su
// nitidez) a UNA frase para el usuario y si ya se puede disparar. Pura, sin cv ni DOM
// (se prueba con números); las esquinas y la nitidez las da `deteccionHoja.ts`.
//
// La regla del Manual: solo hojas, enteras (las 4 esquinas a la vista), llenando la
// pantalla (si no, el texto sale chico), de frente, quietas y enfocadas. Con la hoja
// bien puesta, `estado === 'lista'`.
import { ordenarEsquinas, type Punto } from './documentScanner'

export type EstadoHoja = 'sin-hoja' | 'incompleta' | 'lejos' | 'torcida' | 'movida' | 'borrosa' | 'lista'

/** Todos los umbrales juntos: si en un celular real la guía resulta muy estricta (o muy
 * floja), se afina acá y nada más. Las distancias son fracciones del cuadro. */
export const UMBRALES_HOJA = {
  /** Una esquina más cerca que esto del borde del cuadro = la hoja se corta. */
  margenBorde: 0.015,
  /** La hoja tiene que cubrir al menos esta parte de lo que cabe en el cuadro (por su lado limitante). */
  cobertura: 0.8,
  /** Cuánto más larga puede ser un lado que su opuesto (perspectiva) antes de pedir "de frente". */
  inclinacion: 1.3,
  /** Cuánto se pueden mover las esquinas entre dos mediciones (fracción de la diagonal). */
  movimiento: 0.025,
  /** Varianza del laplaciano mínima dentro de la hoja (cuadro de ~480 px; medida con texto
   * real: enfocado ~8000, algo desenfocado ~600, muy desenfocado ~40). */
  nitidezMin: 120,
  /** Y al menos esta parte del mejor valor reciente (el enfoque que va y viene). */
  nitidezRelativa: 0.45,
} as const

export interface EntradaHoja {
  /** Esquinas detectadas (px del cuadro) o `null`. */
  puntos: Punto[] | null
  cuadro: { ancho: number; alto: number }
  /** `null` si no se pudo medir. */
  nitidez: number | null
  /** Mejor nitidez de los últimos segundos con la hoja a la vista (`null` si no hay). */
  pico: number | null
}

export interface ResultadoHoja {
  estado: EstadoHoja
  /** Una frase corta, en imperativo, para mostrar sobre la imagen. */
  mensaje: string
  /** 0-1: cuánto de lo que cabe llena la hoja (0 sin hoja). */
  cobertura: number
}

const MENSAJES: Record<EstadoHoja, string> = {
  'sin-hoja': 'Busca la hoja: ponla sobre una superficie lisa y de otro color.',
  incompleta: 'Se corta la hoja: aleja el celular hasta ver las 4 esquinas.',
  lejos: 'Acerca el celular: la hoja debe llenar la pantalla.',
  torcida: 'Ponte de frente a la hoja: se ve muy inclinada.',
  movida: 'Mantén firme el celular…',
  borrosa: 'Enfoca: espera a que el texto se vea nítido.',
  lista: 'Hoja lista ✓',
}

const distancia = (a: Punto, b: Punto) => Math.hypot(a.x - b.x, a.y - b.y)

/** Cuánto se movieron las esquinas entre dos mediciones, como fracción de la diagonal del cuadro. */
export function movimientoEsquinas(a: Punto[], b: Punto[], cuadro: { ancho: number; alto: number }): number {
  const [pa, pb] = [ordenarEsquinas(a), ordenarEsquinas(b)]
  const media = pa.reduce((s, p, i) => s + distancia(p, pb[i]), 0) / 4
  return media / Math.hypot(cuadro.ancho, cuadro.alto)
}

/** `anterior`: las esquinas de la medición previa (para saber si la hoja se está moviendo). */
export function evaluarHoja(e: EntradaHoja, anterior: Punto[] | null): ResultadoHoja {
  const resultado = (estado: EstadoHoja, cobertura = 0): ResultadoHoja => ({ estado, mensaje: MENSAJES[estado], cobertura })
  if (!e.puntos || e.puntos.length !== 4) return resultado('sin-hoja')
  const { ancho: W, alto: H } = e.cuadro
  const u = UMBRALES_HOJA

  const [ai, ad, abd, abi] = ordenarEsquinas(e.puntos)
  const arriba = distancia(ai, ad)
  const abajo = distancia(abi, abd)
  const izquierda = distancia(ai, abi)
  const derecha = distancia(ad, abd)
  const anchoHoja = (arriba + abajo) / 2
  const altoHoja = (izquierda + derecha) / 2
  const cobertura = Math.min(1, Math.max(anchoHoja / W, altoHoja / H))

  const cortada = e.puntos.some((p) => p.x < W * u.margenBorde || p.x > W * (1 - u.margenBorde) || p.y < H * u.margenBorde || p.y > H * (1 - u.margenBorde))
  if (cortada) return resultado('incompleta', cobertura)

  if (cobertura < u.cobertura) {
    // Hoja vertical en un cuadro horizontal: acercarse no alcanza, girar el celular sí.
    const girar = W > H && altoHoja > anchoHoja
    return { estado: 'lejos', cobertura, mensaje: girar ? 'Gira el celular a vertical: así la hoja se ve más grande.' : MENSAJES.lejos }
  }

  const razon = (a: number, b: number) => Math.max(a, b) / Math.max(1, Math.min(a, b))
  if (razon(arriba, abajo) > u.inclinacion || razon(izquierda, derecha) > u.inclinacion) return resultado('torcida', cobertura)

  if (anterior && movimientoEsquinas(anterior, e.puntos, e.cuadro) > u.movimiento) return resultado('movida', cobertura)

  if (e.nitidez !== null) {
    const pico = e.pico ?? e.nitidez
    if (e.nitidez < u.nitidezMin || e.nitidez < pico * u.nitidezRelativa) return resultado('borrosa', cobertura)
  }
  return resultado('lista', cobertura)
}
