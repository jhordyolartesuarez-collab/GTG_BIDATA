// Fase 2 (escáner en vivo, docs/CAPTURA_FUENTES_EQUIPO.md): detección de
// contorno de documento + corrección de perspectiva/contraste sobre
// OpenCV.js.
//
// Fase 5 (2026-09-22): `cargarCv`/`detectarContorno`/`corregirPerspectiva`/
// `autoContraste` se mudaron a `scannerWorker.ts` -- corren SIEMPRE dentro
// del Web Worker del escáner, nunca en el hilo principal (ver ese archivo
// para el motivo: CSP + el bug real de `cargarCv`). Acá solo queda
// `ordenarEsquinas`, la única lógica de esta pieza que no toca OpenCV ni DOM
// y por eso es testeable sin un <video> real, sin WASM y sin Worker.
export interface Punto {
  x: number
  y: number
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

/** Fase 6: escala los puntos que devuelve el worker -- detectados sobre un
 * frame REDUCIDO (p.ej. 320px de ancho, ver `INTERVALO_DETECCION_MS` en
 * CameraCapture.tsx; detectar sobre el frame completo sería demasiado lento
 * para sostener ~8fps) -- al tamaño real del `<video>`, para dibujar el
 * cuadrilátero alineado sobre la imagen a resolución completa. Pura, sin DOM,
 * para poder testearla sin un `<video>` real. */
export function escalarPuntosDeteccion(
  puntos: Punto[],
  tamDeteccion: { ancho: number; alto: number },
  tamVideo: { ancho: number; alto: number },
): Punto[] {
  return puntos.map((p) => ({
    x: (p.x * tamVideo.ancho) / tamDeteccion.ancho,
    y: (p.y * tamVideo.alto) / tamDeteccion.alto,
  }))
}
