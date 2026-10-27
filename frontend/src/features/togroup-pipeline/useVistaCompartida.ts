import { useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import type { TogroupVista } from '../../api/togroupPipeline'

//: Mismo orden de claves siempre: comparar por JSON tiene que dar igual
//: venga de este dispositivo o del servidor.
export const vistaJson = (v: TogroupVista) =>
  JSON.stringify({
    batch: v.batch, modo: v.modo, codigos: v.codigos, packing_prefijo: v.packing_prefijo,
    packing_numero: v.packing_numero, incluir_repuestos: v.incluir_repuestos, seleccionados: v.seleccionados,
  })

/** Fichas TOGroup igual en el celular y en la PC (2026-10-27): lo que cambia
 * acá se guarda en el servidor (medio segundo después del último cambio) y lo
 * que guardó otro dispositivo se aplica acá en el próximo sondeo (3 s). Gana el
 * último guardado. Un cambio local todavía sin guardar nunca se pisa.
 * `cargada` es false hasta la primera respuesta: antes no se guarda nada, para
 * que un dispositivo recién abierto no borre lo del otro. */
export function useVistaCompartida(local: TogroupVista, aplicar: (v: TogroupVista) => void) {
  //: JSON del último estado que coincide con el servidor (null = sin cargar).
  const sincronizado = useRef<string | null>(null)
  const version = useRef(0)
  const localJson = vistaJson(local)

  const query = useQuery({
    queryKey: ['togroup-vista'],
    queryFn: ({ signal }) => api.vista(signal),
    refetchInterval: 3000,
    refetchIntervalInBackground: true,
  })

  useEffect(() => {
    if (!query.isSuccess) return
    const remoto = query.data
    const sinCambiosLocales = sincronizado.current === null || localJson === sincronizado.current
    if (remoto && remoto.version > version.current && sinCambiosLocales) {
      version.current = remoto.version
      sincronizado.current = vistaJson(remoto.estado)
      if (sincronizado.current !== localJson) aplicar(remoto.estado)
    } else if (sincronizado.current === null) {
      sincronizado.current = localJson
    }
    // Solo reacciona a lo que llega del servidor; `localJson`/`aplicar` se leen al momento.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query.data, query.isSuccess])

  useEffect(() => {
    if (sincronizado.current === null || localJson === sincronizado.current) return
    const t = setTimeout(() => {
      api.guardarVista(JSON.parse(localJson) as TogroupVista).then(
        (r) => {
          version.current = Math.max(version.current, r.version)
          sincronizado.current = localJson
        },
        () => {
          // ponytail: sin reintento propio; el próximo cambio local vuelve a guardar.
        },
      )
    }, 500)
    return () => clearTimeout(t)
  }, [localJson])

  return { cargada: query.isFetched }
}
