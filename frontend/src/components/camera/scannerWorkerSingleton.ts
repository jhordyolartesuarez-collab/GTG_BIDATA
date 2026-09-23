// Fase 6, Tanda A (2026-09-23): medido por la orquestadora contra Chromium
// real -- cargar + compilar OpenCV.js tarda 3.4s en PC (más en celular).
// Antes `CameraCapture` creaba el Worker al abrir la cámara y lo terminaba
// al cerrarla, así que esa carga se pagaba de nuevo cada vez. Acá el Worker
// pasa a ser un singleton de MÓDULO: se crea una sola vez por pestaña y
// nunca se termina solo por cerrar la cámara -- se precalienta al montar
// `CapturaPanel` (entrar a un producto), antes de que el usuario toque
// "Tomar fotos".
//
// El estado de carga (`listo`/`error-carga`) también vive acá, no en
// `CameraCapture`: si el worker ya terminó de cargar ANTES de que la cámara
// se abra por primera vez, ese mensaje ya se emitió una sola vez y una
// apertura posterior necesita poder leer el estado ACTUAL, no solo
// mensajes futuros -- de ahí `obtenerEstadoWorkerEscaner`/
// `suscribirseEstadoWorkerEscaner` en vez de que cada apertura dependa de
// volver a recibir `listo` por su propio listener.
export type EstadoWorkerEscaner = 'cargando' | 'listo' | 'error'

let worker: Worker | null = null
let estado: EstadoWorkerEscaner = 'cargando'
const listenersEstado = new Set<(estado: EstadoWorkerEscaner) => void>()

function notificar(nuevo: EstadoWorkerEscaner): void {
  estado = nuevo
  listenersEstado.forEach((cb) => cb(nuevo))
}

function crear(): Worker {
  // `notificar`, no una asignación directa a `estado`: tras un `error-carga`
  // y un reintento (próximo `obtenerWorkerEscaner()` tras `descartarWorkerEscaner`),
  // los ya suscritos tienen que enterarse de que se volvió a 'cargando' --
  // si no, se quedan viendo 'error' hasta que llegue el próximo 'listo'.
  notificar('cargando')
  const w = new Worker(new URL('./scannerWorker.ts', import.meta.url), { type: 'module' })
  w.addEventListener('message', (e: MessageEvent<{ tipo: string }>) => {
    if (e.data.tipo === 'listo') notificar('listo')
    else if (e.data.tipo === 'error-carga') {
      notificar('error')
      // El worker quedó sin `cv` cargado -- se descarta para que el PRÓXIMO
      // `obtenerWorkerEscaner()` cree uno nuevo en vez de reintentar para
      // siempre sobre un worker que ya sabemos que no puede cargar OpenCV.
      descartarWorkerEscaner()
    }
  })
  return w
}

export function obtenerWorkerEscaner(): Worker {
  if (!worker) worker = crear()
  return worker
}

/** Precalienta el worker sin quedarse con una referencia -- llamar al montar
 * la pantalla, antes de abrir la cámara. Sin soporte de Web Workers (jsdom
 * en tests, o un navegador sin `Worker`) no hace nada -- `CameraCapture`
 * sigue sin abrir el escáner en ese caso, igual que si `cvError` se hubiera
 * prendido. */
export function precalentarWorkerEscaner(): void {
  if (typeof Worker === 'undefined') return
  obtenerWorkerEscaner()
}

export function obtenerEstadoWorkerEscaner(): EstadoWorkerEscaner {
  return estado
}

/** Devuelve una función para desuscribirse -- mismo patrón que un
 * `useEffect` de React (llamar en el cleanup). */
export function suscribirseEstadoWorkerEscaner(cb: (estado: EstadoWorkerEscaner) => void): () => void {
  listenersEstado.add(cb)
  return () => listenersEstado.delete(cb)
}

export function descartarWorkerEscaner(): void {
  worker?.terminate()
  worker = null
}
