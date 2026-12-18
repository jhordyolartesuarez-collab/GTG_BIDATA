// Cola de subida de las fotos que se toman DESDE la hoja del visor (QC-A):
// "Llegó" sale de la PRIMERA foto del grupo ALLI (Producto) de la captura de
// este packing (ver `foto_llegada` en foto_fuentes_service.py). La evidencia de
// la observación va a OBS, su propia carpeta (2026-10-02; antes iba a ALLI).
//
// Vive a nivel de la página, no de cada hoja: la hoja puede desmontarse (p. ej.
// con el filtro "Pendientes" sale de la lista al revisarse) y la subida no
// debe perderse ni quedarse sin poder mostrar su error. Misma política que la
// cola de CapturaPanel: de a UNA, en orden, y si una falla se PAUSA ahí hasta
// que el usuario reintente o descarte (el orden importa para el PDF).
//
// 2026-10-05: la cola también lleva (a) la versión con perspectiva corregida de las páginas
// del Manual y las etiquetas (`esperaCorregida`/`adjuntarCorregida`, igual que la cola de
// CapturaPanel) y (b) los VIDEOS grabados en la cámara de la app: van al mismo orden y a la
// misma pausa ante un error, con su Reintentar/Descartar.
//
// 2026-10-14 (subida segura): cada foto/video se guarda además en el celular (`colaOffline.ts`)
// apenas se toma y sale de ahí SOLO cuando el servidor respondió que la guardó; al abrir la página
// se retoma lo que quedó. Un corte, un timeout o un 5xx se reintentan solos (con espera creciente)
// y la foto viaja con su `id` como `foto_id`, así que reintentar nunca duplica. Solo un error que
// reintentar no arregla (p. ej. "máximo de fotos") frena la cola y pide Reintentar/Descartar.
//
// 2026-12-18: una subida que deja de avanzar 30 s se corta sola (`subirVigilando`, antes quedaba colgada minutos
// y la cola parecía trabada hasta recargar). Mientras reintenta se ve el motivo, «Reintentar ahora» no espera el
// turno, y al volver la señal (`online`) se reintenta enseguida.
//
// 2026-12-01: si ese error es un rechazo de LA FOTO (400: no es una imagen, tope...), la foto queda
// apartada con su motivo y las demás siguen (`siguienteEnCola`); antes frenaba todo, incluso tras recargar.
import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { CapturaParams, ChipObservacion, TipoFuente } from '../../api/fotosFuentes'
import { ApiClientError } from '../../api/client'
import {
  borrarOffline, guardarOffline, listarOffline, pedirAlmacenamientoPersistente,
  type RegistroOffline,
} from './colaOffline'
import { grupoDeVideo } from './gruposVideo'

export interface FotoEnCola {
  id: string
  /** El packing al que pertenece: una foto recuperada de otra sesión sube a SU packing. */
  params: CapturaParams
  modelo: string
  tipo: TipoFuente
  /** Solo OBS: de qué motivo es evidencia. */
  motivo?: ChipObservacion
  /** Solo Producto: de qué caja es, si viene en varias (ver MedidasProducto.tsx). */
  caja?: string
  file: Blob
  url: string
  /** Un video: sube a los videos de su grupo (`tipo` OBS = Evidencia, cualquier otro = Producto), no a las fotos. */
  video?: boolean
  /** La versión con perspectiva corregida (Manual / Especificaciones). */
  corregida?: Blob
  /** Hubo un cuadrilátero al disparar: una `corregida` viene en camino, así que se espera
   * un poco antes de subir ESTA foto (las demás no esperan nada). */
  esperaCorregida?: boolean
  estado: 'pendiente' | 'subiendo' | 'error'
  error?: unknown
  /** Cuántas veces falló por un motivo que se arregla solo (red, servidor) y se está reintentando;
   * `error` guarda el último motivo, para mostrarlo mientras tanto. */
  intentos?: number
}

//: Tope de espera por la corregida de UNA foto antes de subir el original solo -- el cálculo
//: tarda milisegundos, así que casi siempre ya llegó; si no, se sube sin corrección.
const TOPE_ESPERA_CORREGIDA_MS = 3000
//: Espera entre reintentos automáticos: 2, 4, 8, 16 y luego 30 s.
const esperaReintentoMs = (intento: number) => Math.min(2000 * 2 ** intento, 30_000)
//: Lo que se arregla solo: sin conexión/timeout (status 0), servidor caído o reiniciando (5xx),
//: 408 y 429. Todo lo demás (validación, permisos, sesión) pide una acción.
export const esReintentable = (e: unknown) =>
  e instanceof ApiClientError && (e.status === 0 || e.status >= 500 || e.status === 408 || e.status === 429)
//: El servidor rechazó ESA foto (no es una imagen, tope de fotos, PDF ya importado): reintentarla igual
//: da lo mismo, así que queda a la vista con su motivo y las demás siguen subiendo en vez de esperarla.
//: Visto el 2026-12-01: una foto inválida guardada en el celular volvía primera en cada recarga y frenaba
//: todo hasta borrar los datos del sitio. Sesión, permisos o candado (401/403/409) sí frenan: las
//: siguientes fallarían igual.
export const esRechazoDeLaFoto = (e: unknown) => e instanceof ApiClientError && [400, 413, 415, 422].includes(e.status)
/** La primera de la cola que no quedó apartada por un rechazo del servidor. */
export const siguienteEnCola = <T extends { estado: string; error?: unknown }>(cola: T[]) =>
  cola.find((it) => !(it.estado === 'error' && esRechazoDeLaFoto(it.error)))

const aRegistro = (it: FotoEnCola): RegistroOffline => ({
  id: it.id, params: it.params, modelo: it.modelo, tipo: it.tipo, motivo: it.motivo, caja: it.caja,
  file: it.file, video: it.video, corregida: it.corregida, creado: Date.now(),
})

/** `subir` (buzón, PC apagada): reemplaza la subida a la PC por otra (Supabase) con la misma cola, copia en el
 * celular y reintentos. Los videos no van por ahí: se quedan en el celular hasta que la PC esté encendida. */
export function useSubidaEvidencia(params: CapturaParams, subir?: (item: FotoEnCola, corregida?: Blob) => Promise<void>) {
  const qc = useQueryClient()
  const subirRef = useRef(subir)
  useEffect(() => { subirRef.current = subir })
  const [cola, setCola] = useState<FotoEnCola[]>([])
  const procesando = useRef(false)
  const subioAlgo = useRef(false)
  // Espejo de `cola` para que la espera de la corregida lea lo más reciente sin volver a disparar el efecto.
  const colaRef = useRef<FotoEnCola[]>([])
  useEffect(() => { colaRef.current = cola }, [cola])
  // Posición en el servidor de cada foto ya subida en esta sesión (para reordenar desde la cámara).
  const indices = useRef(new Map<string, { modelo: string; tipo: TipoFuente; indice: number }>())
  const reordenando = useRef<Promise<unknown>>(Promise.resolve())
  // Corta la espera entre reintentos: «Reintentar ahora» o la señal que vuelve.
  const despertar = useRef<() => void>(() => {})
  const dormir = (ms: number) => new Promise<void>((resolve) => {
    const t = setTimeout(resolve, ms)
    despertar.current = () => { clearTimeout(t); resolve() }
  })
  useEffect(() => {
    const alVolver = () => despertar.current()
    window.addEventListener('online', alVolver)
    return () => window.removeEventListener('online', alVolver)
  }, [])

  const encolar = (
    modelo: string, id: string, file: File, tipo: TipoFuente = 'ALLI', motivo?: ChipObservacion, esperaCorregida = false, caja?: string,
  ) => {
    const item: FotoEnCola = { id, params, modelo, tipo, motivo, caja, file, url: URL.createObjectURL(file), esperaCorregida, estado: 'pendiente' }
    pedirAlmacenamientoPersistente()
    void guardarOffline(aRegistro(item)) // la copia en el celular, antes que nada
    setCola((prev) => [...prev, item])
  }
  /** Un video grabado en la cámara de la app: de Producto, o de Evidencia si se grabó en OBS. */
  const encolarVideo = (modelo: string, id: string, video: Blob, tipo: TipoFuente = 'ALLI') => {
    const item: FotoEnCola = { id, params, modelo, tipo, file: video, url: URL.createObjectURL(video), video: true, estado: 'pendiente' }
    pedirAlmacenamientoPersistente()
    void guardarOffline(aRegistro(item))
    setCola((prev) => [...prev, item])
  }
  const adjuntarCorregida = (id: string, corregida: File) => {
    const actual = colaRef.current.find((it) => it.id === id)
    if (actual) void guardarOffline(aRegistro({ ...actual, corregida }))
    setCola((prev) => prev.map((it) => (it.id === id ? { ...it, corregida } : it)))
  }
  const esperarCorregida = async (id: string): Promise<Blob | undefined> => {
    const limite = Date.now() + TOPE_ESPERA_CORREGIDA_MS
    while (Date.now() < limite) {
      const actual = colaRef.current.find((it) => it.id === id)?.corregida
      if (actual) return actual
      await new Promise((resolve) => setTimeout(resolve, 100))
    }
    return colaRef.current.find((it) => it.id === id)?.corregida
  }
  const reintentar = (id: string) => {
    // La que está esperando su próximo intento sale ya; una detenida por error vuelve a la cola.
    if (colaRef.current.some((it) => it.id === id && it.estado === 'subiendo')) return despertar.current()
    setCola((prev) => prev.map((it) => (it.id === id ? { ...it, estado: 'pendiente', error: undefined, intentos: undefined } : it)))
  }
  const descartar = (id: string) => {
    void borrarOffline(id)
    setCola((prev) => {
      const item = prev.find((it) => it.id === id)
      if (item) URL.revokeObjectURL(item.url)
      return prev.filter((it) => it.id !== id)
    })
  }
  // Para la cámara: la que no se pudo subir y está reintentando se marca con «!», no con «…».
  const estadoPorId = (modelo: string) =>
    Object.fromEntries(cola.filter((it) => it.modelo === modelo).map((it) => [it.id, it.intentos ? 'error' as const : it.estado]))

  // Al abrir: retoma lo que una sesión anterior no alcanzó a subir (pestaña cerrada por Android,
  // recarga, backend reiniciado). Sube al packing guardado con cada foto, no al de esta página.
  useEffect(() => {
    let activo = true
    void listarOffline().then((registros) => {
      if (!activo || registros.length === 0) return
      setCola((prev) => {
        const ya = new Set(prev.map((it) => it.id))
        const recuperadas = registros.filter((r) => !ya.has(r.id) && !(subirRef.current && r.video)).map((r): FotoEnCola => ({
          id: r.id, params: r.params, modelo: r.modelo, tipo: r.tipo, motivo: r.motivo, caja: r.caja, file: r.file,
          url: URL.createObjectURL(r.file), video: r.video, corregida: r.corregida, estado: 'pendiente',
        }))
        return recuperadas.length > 0 ? [...prev, ...recuperadas] : prev
      })
    })
    return () => { activo = false }
  }, [])

  useEffect(() => {
    if (procesando.current) return
    const item = siguienteEnCola(cola)
    if (!item || item.estado !== 'pendiente') return
    procesando.current = true
    setCola((prev) => prev.map((it) => (it.id === item.id ? { ...it, estado: 'subiendo' } : it)))
    const subirUno = async () => {
      if (item.video) {
        await api.agregarVideo(item.params, item.modelo, item.file, item.id, grupoDeVideo(item.tipo))
        return
      }
      const corregida = item.esperaCorregida && !item.corregida ? await esperarCorregida(item.id) : item.corregida
      if (subirRef.current) return subirRef.current(item, corregida)
      const r = await api.agregarFoto(item.params, item.modelo, item.tipo, item.file as File, undefined, item.motivo, item.id, item.caja)
      // Original y corregida salen juntas, con el índice recién devuelto.
      if (corregida) await api.guardarCorregida(item.params, item.modelo, item.tipo, r.indice_agregado, corregida)
      indices.current.set(item.id, { modelo: item.modelo, tipo: item.tipo, indice: r.indice_agregado })
    }
    ;(async () => {
      try {
        for (let intento = 0; ; intento++) {
          try {
            await subirUno()
            break
          } catch (error) {
            if (!esReintentable(error)) throw error
            setCola((prev) => prev.map((it) => (it.id === item.id ? { ...it, intentos: intento + 1, error } : it)))
            await dormir(esperaReintentoMs(intento))
            if (!colaRef.current.some((it) => it.id === item.id)) return // la descartaron mientras esperaba
          }
        }
        await borrarOffline(item.id) // recién ahora la copia del celular sobra
        subioAlgo.current = true
        setCola((prev) => {
          const actual = prev.find((it) => it.id === item.id)
          if (actual) URL.revokeObjectURL(actual.url)
          return prev.filter((it) => it.id !== item.id)
        })
      } catch (error) {
        setCola((prev) => prev.map((it) => (it.id === item.id ? { ...it, estado: 'error', error } : it)))
      } finally {
        procesando.current = false
      }
    })()
    // Mismo motivo que la cola de CapturaPanel: solo debe reaccionar a la cola.
  }, [cola])

  // Con la cola vacía se refrescan UNA vez el catálogo (la foto nueva puede ser
  // el "Llegó" de la hoja y cambia el estado rojo/ámbar/verde) y el estado de
  // captura -- no una vez por foto.
  useEffect(() => {
    if (cola.length > 0 || !subioAlgo.current) return
    subioAlgo.current = false
    void qc.invalidateQueries({ queryKey: ['fotos-fuentes-catalogo-packing'] })
    void qc.invalidateQueries({ queryKey: ['fotos-fuentes-estado'] })
  }, [cola.length, qc])

  // Aviso al cerrar la pestaña mientras algo no terminó de subir (un item en
  // 'error' también cuenta: esa foto todavía no llegó al servidor). Con la copia en el celular
  // ya no se pierde, pero si se puede evitar el cierre es más rápido que esperar al reintento.
  useEffect(() => {
    if (cola.length === 0) return
    const avisar = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', avisar)
    return () => window.removeEventListener('beforeunload', avisar)
  }, [cola.length])

  // Mueve una foto ya subida `pasos` lugares (negativo = antes) con intercambios
  // adyacentes, de a uno y en orden. Las fotos de esta sesión quedan contiguas al
  // final de su grupo, así que el vecino siempre es otra de esta sesión.
  // ponytail: si otro dispositivo sube o borra fotos del mismo modelo a la vez, los
  // índices guardados quedan corridos; pasar a ids del servidor si eso pasa.
  const reordenar = (id: string, pasos: number) => {
    const tarea = reordenando.current.then(async () => {
      const foto = indices.current.get(id)
      if (!foto) return
      const hacia = pasos < 0 ? 'arriba' : 'abajo'
      for (let i = 0; i < Math.abs(pasos); i++) {
        const otro = foto.indice + (pasos < 0 ? -1 : 1)
        await api.moverFoto(params, foto.modelo, foto.tipo, foto.indice, hacia)
        indices.current.forEach((f) => {
          if (f !== foto && f.modelo === foto.modelo && f.tipo === foto.tipo && f.indice === otro) f.indice = foto.indice
        })
        foto.indice = otro
      }
      // La primera foto de Producto es el "Llegó": puede haber cambiado.
      void qc.invalidateQueries({ queryKey: ['fotos-fuentes-catalogo-packing'] })
      void qc.invalidateQueries({ queryKey: ['fotos-fuentes-estado'] })
    })
    reordenando.current = tarea.catch(() => undefined)
    return tarea
  }

  // Borra una foto ya subida desde la cámara (soltada en la papelera). En la misma fila que
  // `reordenar`: las de después en su grupo bajan un lugar. Mismo límite de índices que arriba.
  const borrar = (id: string) => {
    const tarea = reordenando.current.then(async () => {
      const foto = indices.current.get(id)
      if (!foto) return
      await api.eliminarFoto(params, foto.modelo, foto.tipo, foto.indice)
      indices.current.delete(id)
      indices.current.forEach((f) => {
        if (f.modelo === foto.modelo && f.tipo === foto.tipo && f.indice > foto.indice) f.indice -= 1
      })
      void qc.invalidateQueries({ queryKey: ['fotos-fuentes-catalogo-packing'] })
      void qc.invalidateQueries({ queryKey: ['fotos-fuentes-estado'] })
    })
    reordenando.current = tarea.catch(() => undefined)
    return tarea
  }

  return { cola, encolar, encolarVideo, adjuntarCorregida, reintentar, descartar, estadoPorId, reordenar, borrar }
}

export type SubidaEvidencia = ReturnType<typeof useSubidaEvidencia>
