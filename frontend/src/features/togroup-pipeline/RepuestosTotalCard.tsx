import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner } from '../../components/feedback/StateViews'
import type { TogroupRepuestosRecoleccion } from '../../types/api'

/** Cabecera de las 8 columnas que se pegan (con o sin ella: la primera línea se ignora). */
const ENCABEZADO_REPUESTOS_TOTAL = [
  'Modelo', 'Descripción', 'N.º de parte (AMS)', 'Unidad', 'Peso (kg)', 'Fácil de dañar',
  'Equipo (CÓDIGO;Nombre)', 'Compatibles (modal togroup)',
].join('\t')

const CLAVE_RECOLECCION = ['togroup', 'repuestos-total', 'recoleccion']

/** Ficha de REPUESTOS TOTAL: el recolector del servidor junta de AMS y del modal
 * "Compatible" de togroup una fila por repuesto (o se pegan a mano) y el servidor genera Aplicación,
 * Recomendaciones, Observaciones (61–79 palabras cada una) y los pares
 * Campo/Valor. No crea lote, no usa Copilot ni toca ningún Excel productivo:
 * el resultado se copia y se pega en la hoja del packing. */
export function RepuestosTotalCard() {
  const [texto, setTexto] = useState('')
  const [copiado, setCopiado] = useState(false)
  const [abierta, setAbierta] = useState<string | null>(null)
  const [modelos, setModelos] = useState('')
  const [desplegada, setDesplegada] = useState(false)
  const generar = useMutation({ mutationFn: () => api.generarRepuestosTotal(texto) })
  const r = generar.data
  const qc = useQueryClient()
  const recoleccion = useQuery({
    queryKey: CLAVE_RECOLECCION,
    queryFn: api.estadoRecoleccionRepuestos,
    enabled: desplegada,
    refetchInterval: (q) => (q.state.data?.corriendo ? 2000 : false),
  })
  const alRecibirEstado = (e: TogroupRepuestosRecoleccion) => qc.setQueryData(CLAVE_RECOLECCION, e)
  const recolectar = useMutation({ mutationFn: () => api.recolectarRepuestosTotal(modelos), onSuccess: alRecibirEstado })
  const parar = useMutation({ mutationFn: api.pararRecoleccionRepuestos, onSuccess: alRecibirEstado })
  const rec = recoleccion.data

  const copiar = async () => {
    if (!r) return
    try {
      await navigator.clipboard.writeText(r.tsv)
      setCopiado(true)
      setTimeout(() => setCopiado(false), 2000)
    } catch {
      setCopiado(false)
    }
  }

  return (
    <details className="card-surface space-y-2 text-sm" onToggle={(e) => setDesplegada(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">Repuestos TOTAL (ficha desde AMS + togroup)</summary>
      <div className="mt-2 space-y-2">
        <p className="text-[var(--color-text-muted)]">
          Recolectar: un modelo por línea. El servidor abre su propio Chrome en la PC servidor y lee AMS y
          togroup (solo lee). La primera vez, o si pide sesión, iniciá sesión en esa ventana y volvé a Recolectar.
        </p>
        <textarea
          aria-label="Modelos a recolectar"
          className="h-24 w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 font-mono text-xs"
          value={modelos}
          onChange={(e) => setModelos(e.target.value)}
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn-primary"
            aria-busy={recolectar.isPending}
            disabled={recolectar.isPending || rec?.corriendo || modelos.trim().length === 0}
            onClick={() => recolectar.mutate()}
          >
            Recolectar
          </button>
          {rec?.corriendo && (
            <button type="button" className="btn-secondary" disabled={parar.isPending} onClick={() => parar.mutate()}>
              Detener
            </button>
          )}
          {rec && !rec.corriendo && rec.filas.length > 0 && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setTexto(rec.filas.join('\n'))
                generar.reset()
              }}
            >
              Pasar {rec.filas.length} fila(s) a la lista
            </button>
          )}
        </div>
        {recolectar.isError && <ErrorBanner error={recolectar.error} />}
        {rec && rec.total > 0 && (
          <div className="space-y-1">
            <p role="status">
              {rec.corriendo ? `Recolectando ${rec.hechos + 1} de ${rec.total}: ${rec.actual}` : 'Recolección terminada'}
              {' · '}{rec.filas.length} recolectado(s)
              {rec.fallos.length > 0 && <> · {rec.fallos.length} sin recolectar</>}
            </p>
            {rec.fallos.length > 0 && (
              <ul role="alert" className="space-y-1 rounded-md border border-[var(--color-border)] p-2">
                {rec.fallos.map((f) => (
                  <li key={f.modelo}><span className="font-mono">{f.modelo}</span>: {f.motivo}</li>
                ))}
              </ul>
            )}
            {rec.avisos.length > 0 && (
              <ul className="text-xs text-[var(--color-text-muted)]">
                {rec.avisos.map((a, i) => (
                  <li key={`${a.modelo}-${i}`}><span className="font-mono">{a.modelo}</span>: {a.motivo}</li>
                ))}
              </ul>
            )}
          </div>
        )}
        <p className="text-[var(--color-text-muted)]">
          Filas a generar (las pasa el recolector o se pegan a mano): una por repuesto, columnas separadas por
          tabulación (se pega directo desde Excel):
          Modelo, Descripción (puede ir vacía: se completa desde TOTAL_ZK), N.º de parte de AMS, Unidad, Peso en kg, Fácil de dañar (Yes/No), Equipo
          tal como sale en AMS (<code>CÓDIGO;Nombre</code>) y el texto del modal «Compatible» de togroup
          (vacío si el repuesto no está en togroup; puede traer saltos de línea, Excel lo copia entrecomillado y se
          lee bien). Nada se completa a ojo: una fila con datos
          faltantes o incoherentes se rechaza con su motivo.
        </p>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => navigator.clipboard?.writeText(ENCABEZADO_REPUESTOS_TOTAL).catch(() => undefined)}
        >
          Copiar encabezado de ejemplo
        </button>
        <textarea
          aria-label="Filas de repuestos TOTAL"
          className="h-40 w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 font-mono text-xs"
          value={texto}
          onChange={(e) => {
            setTexto(e.target.value)
            // Lo mostrado ya no corresponde al texto: se descarta para no copiar fichas viejas.
            if (generar.data || generar.isError) generar.reset()
          }}
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn-primary"
            aria-busy={generar.isPending}
            disabled={generar.isPending || texto.trim().length === 0}
            onClick={() => generar.mutate()}
          >
            {generar.isPending ? 'Generando…' : 'Generar fichas'}
          </button>
          {r && r.fichas.length > 0 && (
            <button type="button" className="btn-secondary" onClick={copiar}>
              {copiado ? 'Copiado' : `Copiar ${r.fichas.length} fila(s) para Excel`}
            </button>
          )}
        </div>
        {generar.isError && <ErrorBanner error={generar.error} />}
        {r && (
          <div className="space-y-2">
            <p role="status">
              {r.resumen.generadas} de {r.resumen.recibidas} generadas
              {r.resumen.rechazadas > 0 && <> · {r.resumen.rechazadas} rechazada(s)</>}
              {r.resumen.a_revisar > 0 && <> · {r.resumen.a_revisar} para revisar</>}
              . El texto copiado trae por fila: Modelo, Aplicación, Recomendaciones, Observaciones y luego
              Campo/Valor en pares.
            </p>
            {r.errores.length > 0 && (
              <ul role="alert" className="space-y-1 rounded-md border border-[var(--color-border)] p-2">
                {r.errores.map((e) => (
                  <li key={`${e.linea}-${e.modelo}`}>
                    Fila {e.linea}
                    {e.modelo && <> (<span className="font-mono">{e.modelo}</span>)</>}: {e.motivo}
                  </li>
                ))}
              </ul>
            )}
            <ul className="max-h-96 space-y-2 overflow-y-auto">
              {r.fichas.map((f) => (
                <li key={f.modelo} className="border-b border-[var(--color-border)] pb-2">
                  <button
                    type="button"
                    className="w-full text-left"
                    aria-expanded={abierta === f.modelo}
                    onClick={() => setAbierta(abierta === f.modelo ? null : f.modelo)}
                  >
                    <span className="font-mono">{f.modelo}</span> · {f.descripcion} ·{' '}
                    {f.palabras.aplicacion}/{f.palabras.recomendaciones}/{f.palabras.observaciones} palabras
                    {f.estado !== 'OK' && <strong> · REVISAR</strong>}
                  </button>
                  {f.advertencias.length > 0 && (
                    <ul className="text-xs text-[var(--color-text-muted)]">
                      {f.advertencias.map((a) => <li key={a}>{a}</li>)}
                    </ul>
                  )}
                  {abierta === f.modelo && (
                    <div className="mt-1 space-y-1">
                      <p><strong>Aplicación:</strong> {f.aplicacion}</p>
                      <p><strong>Recomendaciones:</strong> {f.recomendaciones}</p>
                      <p><strong>Observaciones:</strong> {f.observaciones}</p>
                      <table className="text-xs">
                        <tbody>
                          {f.campos.map((c, i) => (
                            <tr key={`${c.campo}-${i}`}>
                              <td className="pr-3 font-semibold">{c.campo}</td>
                              <td className="font-mono">{c.valor}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  )
}
