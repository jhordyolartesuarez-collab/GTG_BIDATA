// Tiempo real simple entre quienes revisan el mismo packing (2026-10-12): un sondeo liviano
// (`/vivo`: solo carpetas de ESTE packing, sin ZK ni red) cada pocos segundos. Si su `firma`
// cambió (alguien subió una foto, dio un veredicto), se vuelve a pedir el catálogo; y trae quién
// más tiene abierto cada modelo. Sin SSE: un solo sondeo por pantalla, y se pausa con la pestaña oculta.
import { useEffect, useRef } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'

// 2,5 s (2026-10-19): con `/vivo` ya barato (lee las carpetas una vez por cambio), la foto de otro llega antes.
const SONDEO_MS = 2500
const LATIDO_MS = 20000

export function usePackingEnVivo(prefijo: string, numero: string): Record<string, string[]> {
  const qc = useQueryClient()
  const activo = Boolean(prefijo && numero)
  const vivo = useQuery({
    queryKey: ['fotos-fuentes-vivo', prefijo, numero],
    queryFn: async () => (await api.vivoPacking(prefijo, Number(numero))) ?? null,
    enabled: activo, refetchInterval: SONDEO_MS, refetchIntervalInBackground: false, retry: false,
  })
  const firma = vivo.data?.firma
  const previa = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (firma === undefined) return
    if (previa.current !== undefined && previa.current !== firma) {
      void qc.invalidateQueries({ queryKey: ['fotos-fuentes-catalogo-packing', prefijo, numero] })
    }
    previa.current = firma
  }, [firma, prefijo, numero, qc])
  return vivo.data?.revisando ?? {}
}

/** Mientras `activo`, avisa a los demás que este usuario tiene el modelo abierto (y lo quita al salir). */
export function useAvisarRevisando(prefijo: string | undefined, numero: string | number | undefined, modelo: string, activo = true) {
  useEffect(() => {
    if (!activo || !prefijo || numero === undefined || numero === '' || !modelo) return
    const n = Number(numero)
    const enviar = (salir: boolean) => { void Promise.resolve(api.marcarRevisando(prefijo, n, modelo, salir)).catch(() => {}) }
    enviar(false)
    const id = window.setInterval(() => enviar(false), LATIDO_MS)
    return () => { window.clearInterval(id); enviar(true) }
  }, [prefijo, numero, modelo, activo])
}
