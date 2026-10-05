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
import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { CapturaParams, ChipObservacion, TipoFuente } from '../../api/fotosFuentes'

export interface FotoEnCola {
  id: string
  modelo: string
  tipo: TipoFuente
  /** Solo OBS: de qué motivo es evidencia. */
  motivo?: ChipObservacion
  file: Blob
  url: string
  /** Un video (grupo Producto): sube a `VIDEO/`, no a las fotos. */
  video?: boolean
  /** La versión con perspectiva corregida (Manual / Especificaciones). */
  corregida?: File
  /** Hubo un cuadrilátero al disparar: una `corregida` viene en camino, así que se espera
   * un poco antes de subir ESTA foto (las demás no esperan nada). */
  esperaCorregida?: boolean
  estado: 'pendiente' | 'subiendo' | 'error'
  error?: unknown
}

//: Tope de espera por la corregida de UNA foto antes de subir el original solo -- el cálculo
//: tarda milisegundos, así que casi siempre ya llegó; si no, se sube sin corrección.
const TOPE_ESPERA_CORREGIDA_MS = 3000

export function useSubidaEvidencia(params: CapturaParams) {
  const qc = useQueryClient()
  const [cola, setCola] = useState<FotoEnCola[]>([])
  const procesando = useRef(false)
  const subioAlgo = useRef(false)
  // Espejo de `cola` para que la espera de la corregida lea lo más reciente sin volver a disparar el efecto.
  const colaRef = useRef<FotoEnCola[]>([])
  useEffect(() => { colaRef.current = cola }, [cola])
  // Posición en el servidor de cada foto ya subida en esta sesión (para reordenar desde la cámara).
  const indices = useRef(new Map<string, { modelo: string; tipo: TipoFuente; indice: number }>())
  const reordenando = useRef<Promise<unknown>>(Promise.resolve())

  const encolar = (
    modelo: string, id: string, file: File, tipo: TipoFuente = 'ALLI', motivo?: ChipObservacion, esperaCorregida = false,
  ) => {
    setCola((prev) => [...prev, { id, modelo, tipo, motivo, file, url: URL.createObjectURL(file), esperaCorregida, estado: 'pendiente' }])
  }
  /** Un video grabado en la cámara de la app (siempre de Producto). */
  const encolarVideo = (modelo: string, id: string, video: Blob) => {
    setCola((prev) => [...prev, { id, modelo, tipo: 'ALLI', file: video, url: URL.createObjectURL(video), video: true, estado: 'pendiente' }])
  }
  const adjuntarCorregida = (id: string, corregida: File) => {
    setCola((prev) => prev.map((it) => (it.id === id ? { ...it, corregida } : it)))
  }
  const esperarCorregida = async (id: string): Promise<File | undefined> => {
    const limite = Date.now() + TOPE_ESPERA_CORREGIDA_MS
    while (Date.now() < limite) {
      const actual = colaRef.current.find((it) => it.id === id)?.corregida
      if (actual) return actual
      await new Promise((resolve) => setTimeout(resolve, 100))
    }
    return colaRef.current.find((it) => it.id === id)?.corregida
  }
  const reintentar = (id: string) => {
    setCola((prev) => prev.map((it) => (it.id === id ? { ...it, estado: 'pendiente', error: undefined } : it)))
  }
  const descartar = (id: string) => {
    setCola((prev) => {
      const item = prev.find((it) => it.id === id)
      if (item) URL.revokeObjectURL(item.url)
      return prev.filter((it) => it.id !== id)
    })
  }
  const estadoPorId = (modelo: string) =>
    Object.fromEntries(cola.filter((it) => it.modelo === modelo).map((it) => [it.id, it.estado]))

  useEffect(() => {
    if (procesando.current) return
    const item = cola[0]
    if (!item || item.estado !== 'pendiente') return
    procesando.current = true
    setCola((prev) => prev.map((it) => (it.id === item.id ? { ...it, estado: 'subiendo' } : it)))
    ;(async () => {
      try {
        if (item.video) {
          await api.agregarVideo(params, item.modelo, item.file)
        } else {
          const corregida = item.esperaCorregida && !item.corregida ? await esperarCorregida(item.id) : item.corregida
          const r = await (item.motivo
            ? api.agregarFoto(params, item.modelo, item.tipo, item.file as File, undefined, item.motivo)
            : api.agregarFoto(params, item.modelo, item.tipo, item.file as File))
          // Original y corregida salen juntas, con el índice recién devuelto.
          if (corregida) await api.guardarCorregida(params, item.modelo, item.tipo, r.indice_agregado, corregida)
          indices.current.set(item.id, { modelo: item.modelo, tipo: item.tipo, indice: r.indice_agregado })
        }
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
  // 'error' también cuenta: esa foto todavía no llegó al servidor).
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

  return { cola, encolar, encolarVideo, adjuntarCorregida, reintentar, descartar, estadoPorId, reordenar }
}

export type SubidaEvidencia = ReturnType<typeof useSubidaEvidencia>
