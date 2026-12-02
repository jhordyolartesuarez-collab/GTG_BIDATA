// Cola de subida de la bandeja de las OT (2026-11-30). Misma idea que la de fotos-fuentes
// (`useSubidaEvidencia`), más simple porque aquí el orden no importa:
// - cada foto/video se guarda en el celular apenas se toma y sale de ahí SOLO cuando el servidor la guardó;
//   al abrir la página se retoma lo que quedó (base propia: la cola de fotos-fuentes nunca la ve);
// - un corte, un timeout o un 5xx se reintentan solos con espera creciente; mientras uno espera, los demás siguen;
// - lo que reintentar no arregla (p. ej. "no es una imagen") queda con Reintentar/Descartar y no frena al resto.
import { useCallback, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiClientError } from '../../api/client'
import * as api from '../../api/ot'
import { almacenOffline, pedirAlmacenamientoPersistente } from '../fotos-fuentes/colaOffline'

export interface PendienteOt {
  /** El id de la cámara; al servidor viaja como `ot-<id>` (cliente_id), así reintentar nunca duplica. */
  id: string
  ot: number
  file: Blob
  video: boolean
  creado: number
}

type Estado = 'pendiente' | 'subiendo' | 'esperando' | 'error'
export interface EnColaOt extends PendienteOt {
  estado: Estado
  error?: unknown
}

const copia = almacenOffline<PendienteOt>('gtg-subida-ot')
const ESPERAS_MS = [2000, 5000, 15000, 30000]

export const esReintentable = (e: unknown) =>
  !(e instanceof ApiClientError) || e.status >= 500 || e.status === 408 || e.status === 429

export function useSubidaOt() {
  const qc = useQueryClient()
  const [cola, setCola] = useState<EnColaOt[]>([])
  const ocupado = useRef(false)
  const intentos = useRef<Record<string, number>>({})

  const poner = (id: string, cambio: Partial<EnColaOt>) =>
    setCola((c) => c.map((x) => (x.id === id ? { ...x, ...cambio } : x)))

  useEffect(() => {
    let vivo = true
    void copia.listar().then((quedaron) => {
      if (!vivo || quedaron.length === 0) return
      setCola((c) => [...c, ...quedaron.filter((q) => !c.some((x) => x.id === q.id)).map((q) => ({ ...q, estado: 'pendiente' as const }))])
    })
    return () => { vivo = false }
  }, [])

  useEffect(() => {
    if (ocupado.current) return
    const item = cola.find((x) => x.estado === 'pendiente')
    if (!item) return
    ocupado.current = true
    // En un callback y no en el cuerpo del efecto (react-hooks/set-state-in-effect); `ocupado` ya evita arrancar dos.
    void Promise.resolve().then(() => {
      poner(item.id, { estado: 'subiendo', error: undefined })
      return api.subirAdjunto(item.ot, item.file, item.video, `ot-${item.id}`)
    }).then(
      async () => {
        await copia.borrar(item.id)
        delete intentos.current[item.id]
        ocupado.current = false
        setCola((c) => c.filter((x) => x.id !== item.id))
        void qc.invalidateQueries({ queryKey: ['ot', item.ot, 'adjuntos'] })
      },
      (error: unknown) => {
        const n = intentos.current[item.id] ?? 0
        ocupado.current = false
        if (esReintentable(error) && n < ESPERAS_MS.length) {
          intentos.current[item.id] = n + 1
          poner(item.id, { estado: 'esperando', error })
          setTimeout(() => poner(item.id, { estado: 'pendiente' }), ESPERAS_MS[n])
        } else {
          poner(item.id, { estado: 'error', error })
        }
      },
    )
  }, [cola, qc])

  const encolar = useCallback(async (ot: number, id: string, file: Blob, video: boolean) => {
    const registro: PendienteOt = { id, ot, file, video, creado: Date.now() }
    pedirAlmacenamientoPersistente()
    await copia.guardar(registro)
    setCola((c) => [...c, { ...registro, estado: 'pendiente' }])
  }, [])

  const reintentar = useCallback((id: string) => {
    delete intentos.current[id]
    poner(id, { estado: 'pendiente', error: undefined })
  }, [])

  const descartar = useCallback(async (id: string) => {
    await copia.borrar(id)
    setCola((c) => c.filter((x) => x.id !== id))
  }, [])

  /** Para las miniaturas de la cámara: un id ausente se pinta como ya subido. */
  const estadoPorId = useCallback((ot: number) => Object.fromEntries(
    cola.filter((x) => x.ot === ot).map((x) => [x.id, x.estado === 'esperando' ? 'pendiente' : x.estado] as const),
  ) as Record<string, 'pendiente' | 'subiendo' | 'error'>, [cola])

  return { cola, encolar, reintentar, descartar, estadoPorId }
}
