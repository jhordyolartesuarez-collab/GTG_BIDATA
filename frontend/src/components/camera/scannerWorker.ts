// Fase 5 (2026-09-22, docs/CAPTURA_FUENTES_EQUIPO.md): TODO lo que toca
// OpenCV.js corre acá, en un Web Worker de módulo, nunca en el hilo
// principal. Dos bugs reales encontrados cargando el escáner en un
// navegador de verdad (nunca se había hecho hasta ahora -- ver la sección
// Fase 5 de la spec):
//
// 1. `cargarCv()` hacía `mod.default()` tratando el export por defecto como
//    una FACTORY para llamar. El UMD de @techstark/opencv-js en realidad
//    hace `module.exports = factory()` -- `mod.default` YA ES la promesa
//    que esa factory devuelve (`cv(Module)`, patrón MODULARIZE de
//    Emscripten), no una función. Llamarla como función tiraba
//    "TypeError: d is not a function" siempre. Corregido con un import
//    ESTÁTICO (ver más abajo) -- un `import(...)` dinámico seguía roto por
//    otro motivo: el interop CJS->ESM que mete Vite (`__toESM`) envuelve
//    `mod.default` en un objeto con `Promise.prototype` (queda "thenable"
//    sin ser una Promise real) -- devolverlo desde un `.then()` hace que el
//    motor intente llamar `Promise.prototype.then` sobre un receiver
//    incompatible y tira "TypeError: Method Promise.prototype.then called
//    on incompatible receiver". Un import estático no pasa por ese interop
//    con `.then()` encadenado, así que el problema desaparece.
// 2. Aunque se esperara bien esa promesa, el runtime de embind hace `eval()`
//    real (no solo compilar el .wasm) -- con la CSP de la app
//    (`script-src 'self' 'wasm-unsafe-eval'`, sin `'unsafe-eval'` a
//    propósito, ver app/core/security_headers.py) el navegador lo bloquea:
//    "EvalError: ... 'unsafe-eval' is not an allowed source of script".
//    Agregar `'unsafe-eval'` a la CSP de TODA la app expondría el resto del
//    frontend a `eval()`/`new Function()` arbitrario. En cambio, este
//    archivo se sirve con SU PROPIA respuesta HTTP (un chunk propio,
//    `assets/scanner-worker-[hash].js`, nombre determinista fijado en
//    vite.config.ts) y `security_headers.py` le pone una CSP propia con
//    `'unsafe-eval'` SOLO para esa ruta -- el eval queda encerrado en este
//    Worker, que no tiene DOM ni acceso a nada fuera de sí mismo.
//
// Por eso TODO lo que antes vivía en documentScanner.ts y tocaba `cv` se
// mudó acá: `detectarContorno`/`corregirPerspectiva`/`autoContraste` ya no
// reciben un HTMLCanvasElement (no hay DOM en un Worker) sino `ImageData`
// (`cv.matFromImageData` en vez de `cv.imread`). `ordenarEsquinas` se queda
// en documentScanner.ts -- es pura, no toca `cv`, y CameraCapture.tsx no la
// necesita (solo el worker la usa, para corregir perspectiva).
/* eslint-disable @typescript-eslint/no-explicit-any */
import cvListo from '@techstark/opencv-js'
import { ordenarEsquinas, type Punto } from './documentScanner'

export type MensajeEntrante =
  | { tipo: 'detectar'; imageData: ImageData }
  | { tipo: 'corregir'; id: string; imageData: ImageData; esquinas: Punto[] }

export type MensajeSaliente =
  | { tipo: 'listo'; tieneMat: boolean }
  | { tipo: 'error-carga' }
  | { tipo: 'contorno'; puntos: Punto[] | null }
  | { tipo: 'corregida'; id: string; imageData: ImageData }
  | { tipo: 'error'; id: string }

let cvPromise: Promise<any> | null = null

function cargarCv(): Promise<any> {
  // `cvListo` (el default estático de arriba) YA ES la promesa en marcha
  // (ver el punto 1 de arriba) -- nunca se invoca como función.
  if (!cvPromise) cvPromise = Promise.resolve(cvListo as any)
  return cvPromise
}

function detectarContorno(cv: any, imageData: ImageData): Punto[] | null {
  const src = cv.matFromImageData(imageData)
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

    const areaMinima = imageData.width * imageData.height * 0.2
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

/** Corrección de perspectiva (al tamaño real del cuadrilátero) + contraste
 * automático. `esquinas` en las mismas coordenadas que `origen`. Devuelve
 * `ImageData` nueva -- nunca modifica `origen`. */
function corregirPerspectiva(cv: any, origen: ImageData, esquinas: Punto[]): ImageData {
  const [ai, ad, abd, abi] = ordenarEsquinas(esquinas)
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
    autoContraste(cv, dst)
    // Sin DOM no hay `cv.imshow` -- se arma el `ImageData` de salida a mano
    // desde los bytes RGBA del Mat, copiados a un buffer propio (el de la
    // Mat se libera con `.delete()` acá abajo).
    cv.cvtColor(dst, dstRgba, cv.COLOR_RGB2RGBA)
    return new ImageData(new Uint8ClampedArray(dstRgba.data), ancho, alto)
  } finally {
    srcRgba.delete(); src.delete(); srcTri.delete(); dstTri.delete(); M.delete(); dst.delete(); dstRgba.delete()
  }
}

let cv: any = null

cargarCv()
  .then((mod) => {
    cv = mod
    postMessage({ tipo: 'listo', tieneMat: typeof cv.Mat === 'function' } satisfies MensajeSaliente)
  })
  .catch(() => {
    postMessage({ tipo: 'error-carga' } satisfies MensajeSaliente)
  })

self.onmessage = (e: MessageEvent<MensajeEntrante>) => {
  if (!cv) return
  const msg = e.data
  if (msg.tipo === 'detectar') {
    // Si detectarContorno lanza, sigue respondiendo igual (con `puntos:
    // null`) -- si no, el hilo principal se queda esperando esta respuesta
    // para siempre (`detectandoRef` nunca vuelve a `false`) y el escáner
    // deja de detectar en silencio.
    let puntos: Punto[] | null = null
    try {
      puntos = detectarContorno(cv, msg.imageData)
    } catch {
      // puntos ya es null -- solo evita que el hilo principal se quede
      // esperando esta respuesta para siempre.
    }
    postMessage({ tipo: 'contorno', puntos } satisfies MensajeSaliente)
    return
  }
  if (msg.tipo === 'corregir') {
    try {
      const imageData = corregirPerspectiva(cv, msg.imageData, msg.esquinas)
      postMessage({ tipo: 'corregida', id: msg.id, imageData } satisfies MensajeSaliente, [imageData.data.buffer])
    } catch {
      postMessage({ tipo: 'error', id: msg.id } satisfies MensajeSaliente)
    }
  }
}
