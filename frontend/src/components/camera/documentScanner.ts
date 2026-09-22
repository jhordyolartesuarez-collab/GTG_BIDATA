// Fase 2 (escáner en vivo, docs/CAPTURA_FUENTES_EQUIPO.md): detección de
// contorno de documento + corrección de perspectiva/contraste sobre
// OpenCV.js. Separado de CameraCapture.tsx a propósito -- `ordenarEsquinas`
// es la única lógica de esta pieza testeable sin un <video> real ni WASM.
//
// OpenCV.js se carga en diferido (chunk propio, ver vite.config.ts
// chunkFileNames + injectManifest.globIgnores): nunca se importa a nivel de
// módulo, solo dentro de `cargarCv()`, llamada únicamente cuando
// CameraCapture activa el escáner (chips Manual/Especificaciones).
//
// `any` a propósito para el tipo de `cv`: el binding de OpenCV.js es una
// superficie enorme (cientos de clases/funciones) sin tipos publicados que
// coincidan con el objeto que realmente se recibe en tiempo de ejecución --
// tratarlo como `any` en este único archivo es más honesto que pelear con
// tipos generados que no describen lo real.
/* eslint-disable @typescript-eslint/no-explicit-any */

export interface Punto {
  x: number
  y: number
}

let cvPromise: Promise<any> | null = null

/** OpenCV.js exporta una FACTORY (Emscripten `MODULARIZE`), no el módulo ya
 * inicializado -- hay que llamarla y esperar la promesa que devuelve.
 * Confirmado leyendo node_modules/@techstark/opencv-js/dist/opencv.js:
 * termina en `module.exports = cv` donde `cv` es esa factory. */
export function cargarCv(): Promise<any> {
  if (!cvPromise) {
    cvPromise = import('@techstark/opencv-js').then((mod) => (mod as any).default())
  }
  return cvPromise
}

/** Ordena 4 puntos cualesquiera como [arriba-izq, arriba-der, abajo-der,
 * abajo-izq]. `approxPolyDP` los devuelve en el orden en que aparecen sobre
 * el contorno, no en un orden fijo -- sin esto, `getPerspectiveTransform`
 * puede salir torcido o espejado.
 *
 * Heurística estándar (misma que pyimagesearch/OpenCV para este problema):
 * suma (x+y) mínima = arriba-izquierda, máxima = abajo-derecha; resta
 * (x-y) máxima = arriba-derecha, mínima = abajo-izquierda. */
export function ordenarEsquinas(puntos: Punto[]): [Punto, Punto, Punto, Punto] {
  const porSuma = [...puntos].sort((a, b) => a.x + a.y - (b.x + b.y))
  const porResta = [...puntos].sort((a, b) => a.x - a.y - (b.x - b.y))
  const arribaIzq = porSuma[0]
  const abajoDer = porSuma[porSuma.length - 1]
  const arribaDer = porResta[porResta.length - 1]
  const abajoIzq = porResta[0]
  return [arribaIzq, arribaDer, abajoDer, abajoIzq]
}

/** Contorno de documento más grande sobre un frame reducido, en las
 * coordenadas DEL CANVAS que se le pasa (el llamador escala a la escala
 * real). `null` si no encuentra un cuadrilátero razonable -- nunca lanza:
 * el llamador dispara igual, sin corrección. */
export function detectarContorno(cv: any, canvas: HTMLCanvasElement): Punto[] | null {
  const src = cv.imread(canvas)
  const gris = new cv.Mat()
  const borroso = new cv.Mat()
  const bordes = new cv.Mat()
  const dilatado = new cv.Mat()
  const kernel = cv.Mat.ones(3, 3, cv.CV_8U)
  const contornos = new cv.MatVector()
  const jerarquia = new cv.Mat()
  try {
    cv.cvtColor(src, gris, cv.COLOR_RGBA2GRAY)
    cv.GaussianBlur(gris, borroso, new cv.Size(5, 5), 0)
    cv.Canny(borroso, bordes, 50, 150)
    cv.dilate(bordes, dilatado, kernel)
    cv.findContours(dilatado, contornos, jerarquia, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)

    const areaMinima = canvas.width * canvas.height * 0.2
    let mejor: Punto[] | null = null
    let mejorArea = 0
    for (let i = 0; i < contornos.size(); i++) {
      const contorno = contornos.get(i)
      const area = cv.contourArea(contorno)
      if (area > mejorArea && area > areaMinima) {
        const approx = new cv.Mat()
        const perimetro = cv.arcLength(contorno, true)
        cv.approxPolyDP(contorno, approx, 0.02 * perimetro, true)
        if (approx.rows === 4 && cv.isContourConvex(approx)) {
          mejorArea = area
          mejor = [0, 1, 2, 3].map((j) => ({ x: approx.data32S[j * 2], y: approx.data32S[j * 2 + 1] }))
        }
        approx.delete()
      }
      contorno.delete()
    }
    return mejor
  } finally {
    src.delete(); gris.delete(); borroso.delete(); bordes.delete(); dilatado.delete()
    kernel.delete(); contornos.delete(); jerarquia.delete()
  }
}

/** Corrección de perspectiva (al tamaño real del cuadrilátero) + contraste
 * automático. `esquinas` en las mismas coordenadas que `origen`. Devuelve un
 * canvas nuevo -- nunca modifica `origen`. */
export function corregirPerspectiva(cv: any, origen: HTMLCanvasElement, esquinas: Punto[]): HTMLCanvasElement {
  const [ai, ad, abd, abi] = ordenarEsquinas(esquinas)
  const anchoArriba = Math.hypot(ad.x - ai.x, ad.y - ai.y)
  const anchoAbajo = Math.hypot(abd.x - abi.x, abd.y - abi.y)
  const altoIzq = Math.hypot(abi.x - ai.x, abi.y - ai.y)
  const altoDer = Math.hypot(abd.x - ad.x, abd.y - ad.y)
  const ancho = Math.max(1, Math.round(Math.max(anchoArriba, anchoAbajo)))
  const alto = Math.max(1, Math.round(Math.max(altoIzq, altoDer)))

  const srcRgba = cv.imread(origen)
  const src = new cv.Mat()
  const srcTri = cv.matFromArray(4, 1, cv.CV_32FC2, [ai.x, ai.y, ad.x, ad.y, abd.x, abd.y, abi.x, abi.y])
  const dstTri = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, ancho, 0, ancho, alto, 0, alto])
  const M = cv.getPerspectiveTransform(srcTri, dstTri)
  const dst = new cv.Mat()
  try {
    cv.cvtColor(srcRgba, src, cv.COLOR_RGBA2RGB)
    cv.warpPerspective(src, dst, M, new cv.Size(ancho, alto))
    autoContraste(cv, dst)
    const salida = document.createElement('canvas')
    salida.width = ancho
    salida.height = alto
    cv.imshow(salida, dst)
    return salida
  } finally {
    srcRgba.delete(); src.delete(); srcTri.delete(); dstTri.delete(); M.delete(); dst.delete()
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
