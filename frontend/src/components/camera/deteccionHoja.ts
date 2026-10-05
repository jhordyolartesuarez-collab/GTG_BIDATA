// Visión por computador del escáner (OpenCV.js): detectar la hoja en un cuadro de
// la cámara, medir su nitidez y corregirle la perspectiva. Todo lo que toca `cv`
// vive acá, SIN DOM ni `Worker` (recibe y devuelve `{ data, width, height }`), para
// poder probarlo con OpenCV.js real en Node -- `scannerWorker.ts` solo le pone el
// mensaje y el `ImageData`. Compartido por dos tsconfig (DOM y WebWorker): nada
// que exista solo en uno de los dos.
//
// 2026-10-05, "el escáner más potente": además del contorno por bordes (Canny) de
// siempre, busca la hoja como la mayor mancha clara (o oscura) del cuadro -- una
// hoja blanca sobre una mesa sin mucho contraste de bordes ahora se detecta -- y,
// si el contorno no cierra en 4 vértices exactos (esquina doblada, hoja combada),
// lo aproxima con su rectángulo mínimo en vez de perderla. También mide la
// nitidez (varianza del laplaciano dentro de la hoja) para que la cámara avise
// "enfoca" antes de disparar un manual que no se podría leer.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { ordenarEsquinas, type Punto } from './documentScanner'

export interface ImagenRaw {
  data: Uint8ClampedArray
  width: number
  height: number
}

export interface Deteccion {
  /** Las 4 esquinas de la hoja en el cuadro (px del cuadro), o `null` si no hay. */
  puntos: Punto[] | null
  /** Varianza del laplaciano dentro de la hoja (todo el cuadro si no hay hoja):
   * más alto = más nítida. Solo comparable entre cuadros del mismo tamaño. */
  nitidez: number
}

/** Una hoja ocupa al menos esta parte del cuadro para contar como hoja. */
const AREA_MINIMA = 0.2
/** Y como mucho esta: más que eso es el cuadro entero (el fondo, no una hoja) -- sin esto, un
 * cuadro sin hoja o la mesa misma salían como "hoja". */
const AREA_MAXIMA = 0.97
/** Del rectángulo mínimo, cuánto tiene que estar lleno por el contorno para aceptarlo como hoja. */
const SOLIDEZ_MINIMA = 0.88

function cuadrilatero(cv: any, contorno: any): Punto[] | null {
  const perimetro = cv.arcLength(contorno, true)
  const approx = new cv.Mat()
  try {
    cv.approxPolyDP(contorno, approx, 0.02 * perimetro, true)
    if (approx.rows === 4 && cv.isContourConvex(approx)) {
      return [0, 1, 2, 3].map((j) => ({ x: approx.data32S[j * 2], y: approx.data32S[j * 2 + 1] }))
    }
  } finally {
    approx.delete()
  }
  // Esquina doblada o hoja combada: el contorno tiene 5-6 vértices pero llena un rectángulo.
  const rect = cv.minAreaRect(contorno)
  const area = cv.contourArea(contorno)
  const areaRect = rect.size.width * rect.size.height
  if (areaRect <= 0 || area / areaRect < SOLIDEZ_MINIMA) return null
  const rad = (rect.angle * Math.PI) / 180
  const c = Math.cos(rad)
  const s = Math.sin(rad)
  const mw = rect.size.width / 2
  const mh = rect.size.height / 2
  return [[-mw, -mh], [mw, -mh], [mw, mh], [-mw, mh]].map(([dx, dy]) => ({
    x: Math.round(rect.center.x + dx * c - dy * s),
    y: Math.round(rect.center.y + dx * s + dy * c),
  }))
}

/** El mejor cuadrilátero (el de mayor área) entre los contornos de `contornos`. */
function mejorCuadrilatero(
  cv: any, contornos: any, areaMinima: number, areaMaxima: number, previo: { puntos: Punto[]; area: number } | null,
) {
  let mejor = previo
  for (let i = 0; i < contornos.size(); i++) {
    const contorno = contornos.get(i)
    try {
      const area = cv.contourArea(contorno)
      if (area <= areaMinima || area >= areaMaxima || (mejor && area <= mejor.area)) continue
      const puntos = cuadrilatero(cv, contorno)
      if (puntos) mejor = { puntos, area }
    } finally {
      contorno.delete()
    }
  }
  return mejor
}

function varianzaLaplaciano(cv: any, gris: any): number {
  const lap = new cv.Mat()
  const media = new cv.Mat()
  const desvio = new cv.Mat()
  try {
    cv.Laplacian(gris, lap, cv.CV_64F)
    cv.meanStdDev(lap, media, desvio)
    const d = desvio.data64F[0]
    return d * d
  } finally {
    lap.delete(); media.delete(); desvio.delete()
  }
}

export function detectarHoja(cv: any, img: ImagenRaw): Deteccion {
  const src = cv.matFromImageData(img)
  const gris = new cv.Mat()
  const borroso = new cv.Mat()
  const bordes = new cv.Mat()
  const dilatado = new cv.Mat()
  const binaria = new cv.Mat()
  const cerrada = new cv.Mat()
  const kernel3 = cv.Mat.ones(3, 3, cv.CV_8U)
  const kernel5 = cv.Mat.ones(5, 5, cv.CV_8U)
  const contornos = new cv.MatVector()
  const jerarquia = new cv.Mat()
  try {
    cv.cvtColor(src, gris, cv.COLOR_RGBA2GRAY)
    cv.GaussianBlur(gris, borroso, new cv.Size(5, 5), 0)
    const areaMinima = img.width * img.height * AREA_MINIMA
    const areaMaxima = img.width * img.height * AREA_MAXIMA
    let mejor: { puntos: Punto[]; area: number } | null = null

    // 1) Por bordes (lo de siempre).
    cv.Canny(borroso, bordes, 50, 150)
    cv.dilate(bordes, dilatado, kernel3)
    cv.findContours(dilatado, contornos, jerarquia, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)
    mejor = mejorCuadrilatero(cv, contornos, areaMinima, areaMaxima, mejor)

    // 2) Por mancha: hoja clara sobre fondo oscuro (la binaria) o al revés (la invertida).
    for (const tipo of [cv.THRESH_BINARY, cv.THRESH_BINARY_INV]) {
      cv.threshold(borroso, binaria, 0, 255, tipo + cv.THRESH_OTSU)
      cv.morphologyEx(binaria, cerrada, cv.MORPH_CLOSE, kernel5) // une los huecos que deja el texto
      const mv = new cv.MatVector()
      const jer = new cv.Mat()
      try {
        cv.findContours(cerrada, mv, jer, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
        mejor = mejorCuadrilatero(cv, mv, areaMinima, areaMaxima, mejor)
      } finally {
        mv.delete(); jer.delete()
      }
    }

    // Nitidez dentro de la hoja (su rectángulo envolvente, recortado al cuadro).
    let zona = gris
    let recorte: any = null
    if (mejor) {
      const xs = mejor.puntos.map((p) => p.x)
      const ys = mejor.puntos.map((p) => p.y)
      const x0 = Math.max(0, Math.min(...xs))
      const y0 = Math.max(0, Math.min(...ys))
      const x1 = Math.min(img.width, Math.max(...xs))
      const y1 = Math.min(img.height, Math.max(...ys))
      if (x1 - x0 >= 8 && y1 - y0 >= 8) {
        recorte = gris.roi(new cv.Rect(x0, y0, x1 - x0, y1 - y0))
        zona = recorte
      }
    }
    try {
      return { puntos: mejor ? mejor.puntos : null, nitidez: varianzaLaplaciano(cv, zona) }
    } finally {
      recorte?.delete()
    }
  } finally {
    src.delete(); gris.delete(); borroso.delete(); bordes.delete(); dilatado.delete(); binaria.delete(); cerrada.delete()
    kernel3.delete(); kernel5.delete(); contornos.delete(); jerarquia.delete()
  }
}

/** Estira el contraste in-place al rango real de luminancia de la imagen
 * (min-max simple, no por percentiles). `mat` tiene que ser RGB de 3
 * canales -- nunca RGBA: escalar el canal alfa junto con el color rompería
 * la transparencia al dibujar. */
function autoContraste(cv: any, mat: any): void {
  const gris = new cv.Mat()
  try {
    cv.cvtColor(mat, gris, cv.COLOR_RGB2GRAY)
    const { minVal, maxVal } = cv.minMaxLoc(gris)
    const rango = maxVal - minVal
    if (rango < 1) return
    const alpha = 255 / rango
    const beta = -minVal * alpha
    cv.convertScaleAbs(mat, mat, alpha, beta)
  } finally {
    gris.delete()
  }
}

/** Una hoja con sombras o luz despareja ("a un lado se lee, al otro no"): se divide
 * cada píxel por el brillo del papel de su alrededor y todo el papel queda parejo.
 * Solo si la imagen es mayormente clara (papel blanco): una carátula oscura se
 * convertiría en blanco. In-place sobre `mat` RGB de 3 canales. */
function parejarIluminacion(cv: any, mat: any): void {
  const gris = new cv.Mat()
  try {
    cv.cvtColor(mat, gris, cv.COLOR_RGB2GRAY)
    if (cv.mean(gris)[0] < 150) return
  } finally {
    gris.delete()
  }
  const lado = Math.max(15, Math.round(Math.min(mat.cols, mat.rows) / 12) | 1)
  const kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, new cv.Size(lado, lado))
  const fondo = new cv.Mat()
  try {
    // El cierre borra el texto (oscuro y fino) y deja el papel; el desenfoque suaviza el resultado.
    cv.morphologyEx(mat, fondo, cv.MORPH_CLOSE, kernel)
    cv.GaussianBlur(fondo, fondo, new cv.Size(lado | 1, lado | 1), 0)
    cv.divide(mat, fondo, mat, 255)
  } finally {
    kernel.delete(); fondo.delete()
  }
}

/** Las esquinas movidas `fraccion` de su distancia al centro hacia dentro. */
function recortarBorde(esquinas: [Punto, Punto, Punto, Punto], fraccion: number): [Punto, Punto, Punto, Punto] {
  const cx = esquinas.reduce((s, p) => s + p.x, 0) / 4
  const cy = esquinas.reduce((s, p) => s + p.y, 0) / 4
  const mover = (p: Punto): Punto => ({ x: p.x + (cx - p.x) * fraccion, y: p.y + (cy - p.y) * fraccion })
  return [mover(esquinas[0]), mover(esquinas[1]), mover(esquinas[2]), mover(esquinas[3])]
}

/** Corrección de perspectiva (al tamaño real del cuadrilátero) + papel parejo +
 * contraste automático. `esquinas` en las mismas coordenadas que `origen`. Devuelve
 * una imagen nueva -- nunca modifica `origen`. */
export function corregirPerspectiva(cv: any, origen: ImagenRaw, esquinas: Punto[]): ImagenRaw {
  // El cuadrilátero detectado cae justo sobre el borde del papel y a veces incluye un hilo de la mesa:
  // se aprieta un poco hacia el centro para que la hoja enderezada no lleve borde oscuro.
  const [ai, ad, abd, abi] = recortarBorde(ordenarEsquinas(esquinas), 0.006)
  const anchoArriba = Math.hypot(ad.x - ai.x, ad.y - ai.y)
  const anchoAbajo = Math.hypot(abd.x - abi.x, abd.y - abi.y)
  const altoIzq = Math.hypot(abi.x - ai.x, abi.y - ai.y)
  const altoDer = Math.hypot(abd.x - ad.x, abd.y - ad.y)
  const ancho = Math.max(1, Math.round(Math.max(anchoArriba, anchoAbajo)))
  const alto = Math.max(1, Math.round(Math.max(altoIzq, altoDer)))

  const srcRgba = cv.matFromImageData(origen)
  const src = new cv.Mat()
  const srcTri = cv.matFromArray(4, 1, cv.CV_32FC2, [ai.x, ai.y, ad.x, ad.y, abd.x, abd.y, abi.x, abi.y])
  const dstTri = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, ancho, 0, ancho, alto, 0, alto])
  const M = cv.getPerspectiveTransform(srcTri, dstTri)
  const dst = new cv.Mat()
  const dstRgba = new cv.Mat()
  try {
    cv.cvtColor(srcRgba, src, cv.COLOR_RGBA2RGB)
    cv.warpPerspective(src, dst, M, new cv.Size(ancho, alto))
    parejarIluminacion(cv, dst)
    autoContraste(cv, dst)
    // Sin DOM no hay `cv.imshow` -- se arma la imagen de salida a mano desde los
    // bytes RGBA del Mat, copiados a un buffer propio (el de la Mat se libera
    // con `.delete()` acá abajo).
    cv.cvtColor(dst, dstRgba, cv.COLOR_RGB2RGBA)
    return { data: new Uint8ClampedArray(dstRgba.data), width: ancho, height: alto }
  } finally {
    srcRgba.delete(); src.delete(); srcTri.delete(); dstTri.delete(); M.delete(); dst.delete(); dstRgba.delete()
  }
}
