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
//
// 2026-10-05: el trabajo con `cv` (detectar la hoja, medir su nitidez, corregir la
// perspectiva) pasó a `deteccionHoja.ts`, sin DOM ni Worker, para probarlo con
// OpenCV real en Node; este archivo solo carga OpenCV y atiende los mensajes.

/* eslint-disable @typescript-eslint/no-explicit-any */
import cvListo from '@techstark/opencv-js'
import { corregirPerspectiva, detectarHoja } from './deteccionHoja'
import type { Punto } from './documentScanner'

export type MensajeEntrante =
  | { tipo: 'detectar'; imageData: ImageData }
  | { tipo: 'corregir'; id: string; imageData: ImageData; esquinas: Punto[] }

export type MensajeSaliente =
  | { tipo: 'listo'; tieneMat: boolean }
  | { tipo: 'error-carga' }
  | { tipo: 'contorno'; puntos: Punto[] | null; nitidez: number | null }
  | { tipo: 'corregida'; id: string; imageData: ImageData }
  | { tipo: 'error'; id: string }

let cvPromise: Promise<any> | null = null

function cargarCv(): Promise<any> {
  // `cvListo` (el default estático de arriba) YA ES la promesa en marcha
  // (ver el punto 1 de arriba) -- nunca se invoca como función.
  if (!cvPromise) cvPromise = Promise.resolve(cvListo as any)
  return cvPromise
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
    // Si la detección lanza, sigue respondiendo igual (con `puntos: null`) -- si
    // no, el hilo principal se queda esperando esta respuesta para siempre
    // (`detectandoRef` nunca vuelve a `false`) y el escáner deja de detectar en silencio.
    let puntos: Punto[] | null = null
    let nitidez: number | null = null
    try {
      const d = detectarHoja(cv, msg.imageData)
      puntos = d.puntos
      nitidez = d.nitidez
    } catch {
      // puntos y nitidez ya son null -- solo evita que el hilo principal se quede
      // esperando esta respuesta para siempre.
    }
    postMessage({ tipo: 'contorno', puntos, nitidez } satisfies MensajeSaliente)
    return
  }
  if (msg.tipo === 'corregir') {
    try {
      const salida = corregirPerspectiva(cv, msg.imageData, msg.esquinas)
      // `new Uint8ClampedArray(...)` ya es una copia propia: su buffer se transfiere sin tocar nada más.
      const imageData = new ImageData(salida.data as Uint8ClampedArray<ArrayBuffer>, salida.width, salida.height)
      postMessage({ tipo: 'corregida', id: msg.id, imageData } satisfies MensajeSaliente, [imageData.data.buffer])
    } catch {
      postMessage({ tipo: 'error', id: msg.id } satisfies MensajeSaliente)
    }
  }
}
