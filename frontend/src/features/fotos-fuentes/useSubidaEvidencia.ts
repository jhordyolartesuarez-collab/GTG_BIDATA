// Cola de subida de las fotos que se toman DESDE la hoja del visor (QC-A):
// "Llegó" sale de la PRIMERA foto del grupo ALLI (Producto) de la captura de
// este packing (ver `foto_llegada` en foto_fuentes_service.py). La evidencia de
// la observación va a OBS, su propia carpeta (2026-10-02; antes iba a ALLI).
//
// Vive a nivel de la página, no de cada hoja: la hoja puede desmontarse (p. ej.
// con el filtro "Pendientes" sale de la lista al revisarse) y la subida no
// debe perderse ni quedarse sin poder mostrar su error. Misma política que la
// cola de CapturaPanel: de a UNA, en orden, y si una falla se PAUSA ahí hasta
// que el usuario reintente o descarte (el orden importa para el PDF). Sin
// corrección de perspectiva: ALLI son fotos del objeto, no páginas.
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
  file: File
  url: string
  estado: 'pendiente' | 'subiendo' | 'error'
  error?: unknown
}

export function useSubidaEvidencia(params: CapturaParams) {
  const qc = useQueryClient()
  const [cola, setCola] = useState<FotoEnCola[]>([])
  const procesando = useRef(false)
  const subioAlgo = useRef(false)

  const encolar = (modelo: string, id: string, file: File, tipo: TipoFuente = 'ALLI', motivo?: ChipObservacion) => {
    setCola((prev) => [...prev, { id, modelo, tipo, motivo, file, url: URL.createObjectURL(file), estado: 'pendiente' }])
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
        await (item.motivo
          ? api.agregarFoto(params, item.modelo, item.tipo, item.file, undefined, item.motivo)
          : api.agregarFoto(params, item.modelo, item.tipo, item.file))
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

  return { cola, encolar, reintentar, descartar, estadoPorId }
}

export type SubidaEvidencia = ReturnType<typeof useSubidaEvidencia>
