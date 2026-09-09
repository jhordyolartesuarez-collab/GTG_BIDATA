import { useCallback, useMemo, useRef, useState } from 'react'
import * as importsApi from '../../api/imports'
import { StatusBadge, type BadgeTone } from '../common/StatusBadge'
import { ErrorBanner } from '../feedback/StateViews'
import type {
  CeldaComparada,
  DecisionCelda,
  FilaComparada,
  ImportAnalysis,
  ClasificacionCelda,
} from '../../types/api'

/**
 * Reimportación de un `.xlsx` editado, con la comparación de tres vías.
 *
 * Tarjetas, no tabla, y a propósito
 * ---------------------------------
 * La misma pieza sirve en 390x844 y en escritorio. Una tabla de 90 columnas no
 * cabe en un celular, y mantener dos componentes en paralelo garantiza que uno
 * de los dos se quede atrás. Lo que cambia entre tamaños es el ancho, no el
 * contenido ni las acciones.
 *
 * El resultado NO se guarda aquí
 * ------------------------------
 * Este panel produce filas resueltas y se las entrega a Modo Híbrido, que las
 * mete por el pipeline de siempre (auditoría previa -> dry-run -> guardado).
 * No hay aquí ninguna llamada que escriba.
 */

const CLASIFICACION_TEXTO: Record<ClasificacionCelda, string> = {
  NO_CHANGE: 'Sin cambio',
  USER_CHANGED_SOURCE_UNCHANGED: 'Lo cambiaste tú',
  USER_CHANGED_SOURCE_CHANGED_SAME_VALUE: 'Mismo valor por los dos lados',
  USER_CHANGED_SOURCE_CHANGED_DIFFERENT: 'Conflicto: cambió de dos formas',
  USER_CLEARED_SOURCE_UNCHANGED: 'Lo vaciaste (borrado)',
  USER_CLEARED_SOURCE_CHANGED: 'Conflicto: lo vaciaste y además cambió',
  SOURCE_CHANGED_USER_UNCHANGED: 'Cambió en el sistema, tú no lo tocaste',
  SOURCE_PRODUCT_MISSING: 'El producto ya no existe',
  IDENTITY_CHANGED: 'Cambió el Modelo o el SKU',
  ROW_MOVED: 'El producto se movió de fila',
  CALCULADAS_IGNORADAS: 'Columna calculada: se ignora',
  USER_CLEARED_SIN_EVIDENCIA: 'Lo vaciaste, sin original con el que comparar',
  USER_CHANGED_SIN_EVIDENCIA: 'Valor distinto, sin original con el que comparar',
}

const CLASIFICACION_TONO: Record<ClasificacionCelda, BadgeTone> = {
  NO_CHANGE: 'neutral',
  USER_CHANGED_SOURCE_UNCHANGED: 'success',
  USER_CHANGED_SOURCE_CHANGED_SAME_VALUE: 'neutral',
  USER_CHANGED_SOURCE_CHANGED_DIFFERENT: 'danger',
  USER_CLEARED_SOURCE_UNCHANGED: 'warning',
  USER_CLEARED_SOURCE_CHANGED: 'danger',
  SOURCE_CHANGED_USER_UNCHANGED: 'info',
  SOURCE_PRODUCT_MISSING: 'danger',
  IDENTITY_CHANGED: 'danger',
  ROW_MOVED: 'info',
  CALCULADAS_IGNORADAS: 'calculated',
  USER_CLEARED_SIN_EVIDENCIA: 'warning',
  USER_CHANGED_SIN_EVIDENCIA: 'warning',
}

const DECISION_TEXTO: Record<DecisionCelda, string> = {
  PENDIENTE: 'Sin decidir',
  ACEPTAR_IMPORTADO: 'Se aplica lo del archivo',
  CONSERVAR_PRODUCTIVO: 'Se conserva lo del sistema',
  RESTAURAR_ORIGINAL: 'Se vuelve al valor exportado',
  CONFIRMAR_BORRADO: 'Se borra',
  CORREGIR: 'Corregido a mano',
}

const FILTROS = [
  { id: 'TODOS', etiqueta: 'Todo' },
  { id: 'CONFLICTOS', etiqueta: 'Conflictos' },
  { id: 'PENDIENTES', etiqueta: 'Sin decidir' },
  { id: 'APLICAR', etiqueta: 'Se aplican' },
  { id: 'BORRADOS', etiqueta: 'Borrados' },
  { id: 'CALCULADAS', etiqueta: 'Calculadas' },
] as const
type FiltroId = (typeof FILTROS)[number]['id']

interface DecisionLocal {
  decision: DecisionCelda
  valor: string | null
}

type Resolucion = 'OMITIR' | 'APLICAR'

export interface ImportPanelProps {
  /** Recibe las filas ya resueltas, listas para el pipeline común. */
  onFilasResueltas: (filas: Record<string, string | null>[]) => void
  /** Lleva el foco a una celda de la grilla (solo escritorio). Se identifica
   * por Modelo, no por número de fila: la identidad manda. */
  onIrACelda?: (modelo: string | null, columna: string) => void
}

const clave = (posicion: number, columna: string) => `${posicion}|${columna}`

function Valor({ etiqueta, valor, resaltado }: { etiqueta: string; valor: string | null; resaltado?: boolean }) {
  return (
    <div className="min-w-0">
      <p className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{etiqueta}</p>
      <p
        className={`break-words text-sm ${resaltado ? 'font-semibold' : ''} ${
          valor === null ? 'italic text-[var(--color-text-muted)]' : ''
        }`}
      >
        {valor === null ? '(vacío)' : valor}
      </p>
    </div>
  )
}

export function ImportPanel({ onFilasResueltas, onIrACelda }: ImportPanelProps) {
  const entradaArchivo = useRef<HTMLInputElement>(null)
  const contenedor = useRef<HTMLDivElement>(null)
  const [analisis, setAnalisis] = useState<ImportAnalysis | null>(null)
  const [nombreArchivo, setNombreArchivo] = useState<string | null>(null)
  const [progreso, setProgreso] = useState<importsApi.ProgresoSubida | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [filtro, setFiltro] = useState<FiltroId>('TODOS')
  const [decisiones, setDecisiones] = useState<Map<string, DecisionLocal>>(new Map())
  const [historial, setHistorial] = useState<{ clave: string; anterior?: DecisionLocal }[]>([])
  const [resoluciones, setResoluciones] = useState<Map<number, Resolucion>>(new Map())
  const [editando, setEditando] = useState<string | null>(null)
  const [indiceNavegacion, setIndiceNavegacion] = useState(0)

  async function subir(archivo: File) {
    setError(null)
    setAnalisis(null)
    setDecisiones(new Map())
    setHistorial([])
    setResoluciones(new Map())
    setNombreArchivo(archivo.name)
    setProgreso({ porcentaje: 0, analizando: false })
    const { promesa } = importsApi.analizarImportacion(archivo, setProgreso)
    try {
      setAnalisis(await promesa)
    } catch (e) {
      setError(e)
    } finally {
      setProgreso(null)
    }
  }

  function decidir(fila: FilaComparada, celda: CeldaComparada, decision: DecisionCelda, valor: string | null) {
    const k = clave(fila.posicion, celda.columna)
    setHistorial((h) => [...h, { clave: k, anterior: decisiones.get(k) }])
    setDecisiones((mapa) => new Map(mapa).set(k, { decision, valor }))
    setEditando(null)
  }

  function deshacer() {
    const ultimo = historial[historial.length - 1]
    if (!ultimo) return
    setHistorial((h) => h.slice(0, -1))
    setDecisiones((mapa) => {
      const copia = new Map(mapa)
      if (ultimo.anterior) copia.set(ultimo.clave, ultimo.anterior)
      else copia.delete(ultimo.clave)
      return copia
    })
  }

  // `useCallback` para poder declararla como dependencia de los `useMemo` que
  // la usan: la decisión viva de una celda cambia con `decisiones`, y un filtro
  // que no se recalculara con ella mostraría el estado anterior.
  const estadoDe = useCallback(
    (fila: FilaComparada, celda: CeldaComparada): DecisionLocal & { manual: boolean } => {
      const local = decisiones.get(clave(fila.posicion, celda.columna))
      if (local) return { ...local, manual: true }
      return { decision: celda.decision, valor: celda.propuesto_final, manual: false }
    },
    [decisiones],
  )

  const filasVisibles = useMemo(() => {
    if (!analisis) return []
    return analisis.filas
      .map((fila) => ({
        fila,
        celdas: fila.celdas.filter((celda) => {
          const { decision } = estadoDe(fila, celda)
          if (filtro === 'TODOS') return true
          if (filtro === 'CONFLICTOS') return celda.bloqueante
          if (filtro === 'PENDIENTES') return decision === 'PENDIENTE'
          if (filtro === 'APLICAR') return decision === 'ACEPTAR_IMPORTADO' || decision === 'CORREGIR'
          if (filtro === 'BORRADOS') return decision === 'CONFIRMAR_BORRADO'
          return celda.calculada
        }),
      }))
      .filter(({ fila, celdas }) => celdas.length > 0 || (filtro === 'TODOS' && fila.bloqueante))
  }, [analisis, filtro, estadoDe])

  const celdasNavegables = useMemo(
    () => filasVisibles.flatMap(({ fila, celdas }) => celdas.map((celda) => ({ fila, celda }))),
    [filasVisibles],
  )

  const pendientesBloqueantes = useMemo(() => {
    if (!analisis) return 0
    return analisis.filas.reduce(
      (total, fila) =>
        total + fila.celdas.filter((c) => c.bloqueante && estadoDe(fila, c).decision === 'PENDIENTE').length,
      0,
    )
  }, [analisis, estadoDe])

  const filasSinResolver = useMemo(() => {
    if (!analisis) return 0
    return analisis.filas.filter((f) => f.requiere_resolucion && !resoluciones.has(f.posicion)).length
  }, [analisis, resoluciones])

  // Filas que el archivo trae mal (duplicadas, sin Modelo/SKU, con identidad
  // contradictoria) y que aquí no se pueden arreglar: se corrigen en el
  // archivo. Bloquean el lote en vez de caerse en silencio -- es lo mismo que
  // hace la auditoría previa con un lote pegado, y dejarlas fuera sin decirlo
  // sería peor que no dejar continuar.
  const filasIrrecuperables = useMemo(() => {
    if (!analisis) return 0
    return analisis.filas.filter(
      (f) => f.bloqueante && !f.requiere_resolucion && Object.keys(f.fila_propuesta).length === 0,
    ).length
  }, [analisis])

  const puedeAplicar =
    analisis != null && pendientesBloqueantes === 0 && filasSinResolver === 0 && filasIrrecuperables === 0

  function aplicar() {
    if (!analisis) return
    const filas: Record<string, string | null>[] = []
    for (const fila of analisis.filas) {
      if (resoluciones.get(fila.posicion) === 'OMITIR') continue
      if (fila.requiere_resolucion && resoluciones.get(fila.posicion) !== 'APLICAR') continue
      if (Object.keys(fila.fila_propuesta).length === 0) continue
      const resuelta: Record<string, string | null> = { ...fila.fila_propuesta }
      for (const celda of fila.celdas) {
        if (celda.calculada) continue
        const { decision, valor } = estadoDe(fila, celda)
        // Una celda sin decidir conserva lo productivo: no se aplica sola.
        resuelta[celda.columna] = decision === 'PENDIENTE' ? celda.productivo_actual : valor
      }
      filas.push(resuelta)
    }
    onFilasResueltas(filas)
  }

  function navegar(salto: number) {
    if (celdasNavegables.length === 0) return
    const siguiente = (indiceNavegacion + salto + celdasNavegables.length) % celdasNavegables.length
    setIndiceNavegacion(siguiente)
    const objetivo = celdasNavegables[siguiente]
    const destino = contenedor.current?.querySelector(
      `[data-celda="${clave(objetivo.fila.posicion, objetivo.celda.columna)}"]`,
    )
    // `scrollIntoView` no existe en jsdom ni en algunos navegadores antiguos;
    // navegar es una comodidad y nunca debe tumbar la pantalla.
    if (destino instanceof HTMLElement && typeof destino.scrollIntoView === 'function') {
      destino.scrollIntoView({ block: 'center', behavior: 'smooth' })
    }
  }

  return (
    <div className="space-y-4" ref={contenedor}>
      <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
        <p className="text-sm font-medium">Volver a subir un archivo exportado</p>
        <p className="mt-1 text-sm text-[var(--color-text-muted)]">
          Se compara cada celda contra lo que se exportó y contra lo que hay ahora en el sistema. Nada se
          guarda aquí: al terminar, los cambios pasan por la auditoría previa de siempre.
        </p>
        <input
          ref={entradaArchivo}
          type="file"
          accept=".xlsx"
          aria-label="Archivo .xlsx editado"
          className="mt-3 block w-full text-sm file:mr-3 file:min-h-11 file:rounded-md file:border-0 file:bg-[var(--color-info)] file:px-4 file:text-sm file:font-medium file:text-white"
          onChange={(e) => {
            const archivo = e.target.files?.[0]
            if (archivo) void subir(archivo)
            e.target.value = ''
          }}
        />

        {progreso && (
          <div className="mt-3" role="status" aria-live="polite">
            <p className="text-sm">
              {progreso.analizando
                ? `Analizando ${nombreArchivo}…`
                : `Subiendo ${nombreArchivo}… ${progreso.porcentaje ?? 0}%`}
            </p>
            <div
              className="mt-1 h-2 w-full overflow-hidden rounded-full bg-[var(--color-neutral-bg)]"
              role="progressbar"
              aria-valuenow={progreso.analizando ? 100 : (progreso.porcentaje ?? undefined)}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div
                className="h-full bg-[var(--color-info)] transition-all"
                style={{ width: `${progreso.analizando ? 100 : (progreso.porcentaje ?? 0)}%` }}
              />
            </div>
          </div>
        )}
        {error != null && <ErrorBanner error={error} />}
      </div>

      {analisis && (
        <>
          <ResumenImportacionVista analisis={analisis} pendientes={pendientesBloqueantes} />

          <div className="flex flex-wrap items-center gap-2">
            {FILTROS.map((f) => (
              <button
                key={f.id}
                type="button"
                aria-pressed={filtro === f.id}
                onClick={() => {
                  setFiltro(f.id)
                  setIndiceNavegacion(0)
                }}
                className={`min-h-11 rounded-full border px-3 text-sm ${
                  filtro === f.id
                    ? 'border-[var(--color-info)] bg-[var(--color-info-bg)] text-[var(--color-info)]'
                    : 'border-[var(--color-border)]'
                }`}
              >
                {f.etiqueta}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => navegar(-1)}
              disabled={celdasNavegables.length === 0}
              className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm disabled:opacity-40"
            >
              ← Anterior
            </button>
            <button
              type="button"
              onClick={() => navegar(1)}
              disabled={celdasNavegables.length === 0}
              className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm disabled:opacity-40"
            >
              Siguiente →
            </button>
            <span className="text-sm text-[var(--color-text-muted)]">
              {celdasNavegables.length === 0
                ? 'Sin celdas en este filtro'
                : `${Math.min(indiceNavegacion + 1, celdasNavegables.length)} de ${celdasNavegables.length}`}
            </span>
            <button
              type="button"
              onClick={deshacer}
              disabled={historial.length === 0}
              className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm disabled:opacity-40"
            >
              Deshacer ({historial.length})
            </button>
          </div>

          <div className="space-y-3">
            {filasVisibles.map(({ fila, celdas }) => (
              <article
                key={fila.posicion}
                className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
              >
                <header className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-medium">
                      {fila.modelo ?? '(sin Modelo)'} / {fila.sku ?? '(sin SKU)'}
                    </p>
                    <p className="text-xs text-[var(--color-text-muted)]">
                      Fila {fila.posicion} del archivo
                      {fila.excel_row != null && ` · fila ${fila.excel_row} del sistema`}
                      {fila.celdas_sin_cambio > 0 && ` · ${fila.celdas_sin_cambio} celda(s) sin cambio`}
                    </p>
                  </div>
                  <StatusBadge
                    label={fila.clasificacion}
                    tone={fila.bloqueante ? 'danger' : fila.clasificacion === 'NUEVO' ? 'success' : 'info'}
                  />
                </header>

                {fila.errores.map((mensaje) => (
                  <p key={mensaje} role="alert" className="mt-2 text-sm text-[var(--color-danger)]">
                    {mensaje}
                  </p>
                ))}
                {fila.advertencias.map((mensaje) => (
                  <p key={mensaje} className="mt-2 text-sm text-[var(--color-warning)]">
                    {mensaje}
                  </p>
                ))}

                {fila.requiere_resolucion && (
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setResoluciones((m) => new Map(m).set(fila.posicion, 'OMITIR'))}
                      className={`min-h-11 rounded-md border px-3 text-sm ${
                        resoluciones.get(fila.posicion) === 'OMITIR'
                          ? 'border-[var(--color-info)] bg-[var(--color-info-bg)]'
                          : 'border-[var(--color-border)]'
                      }`}
                    >
                      Dejar esta fila fuera
                    </button>
                    <button
                      type="button"
                      onClick={() => setResoluciones((m) => new Map(m).set(fila.posicion, 'APLICAR'))}
                      className={`min-h-11 rounded-md border px-3 text-sm ${
                        resoluciones.get(fila.posicion) === 'APLICAR'
                          ? 'border-[var(--color-info)] bg-[var(--color-info-bg)]'
                          : 'border-[var(--color-border)]'
                      }`}
                    >
                      {fila.requiere_resolucion === 'IDENTIDAD'
                        ? `Conservar ${fila.modelo_exportado} / ${fila.sku_exportado} y aplicar el resto`
                        : 'Tratarlo como producto nuevo'}
                    </button>
                  </div>
                )}

                <ul className="mt-2 space-y-2">
                  {celdas.map((celda) => {
                    const estado = estadoDe(fila, celda)
                    const k = clave(fila.posicion, celda.columna)
                    return (
                      <li
                        key={celda.columna}
                        data-celda={k}
                        className={`rounded-md border p-2 ${
                          celda.bloqueante && estado.decision === 'PENDIENTE'
                            ? 'border-[var(--color-danger)]'
                            : 'border-[var(--color-border)]'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-medium">{celda.encabezado}</p>
                          <StatusBadge
                            label={CLASIFICACION_TEXTO[celda.clasificacion]}
                            tone={CLASIFICACION_TONO[celda.clasificacion]}
                          />
                        </div>

                        {celda.calculada ? (
                          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                            <Valor etiqueta="Traía el archivo" valor={celda.importado} />
                            <Valor etiqueta="Valor confiable" valor={celda.valor_confiable} resaltado />
                            <p className="col-span-full text-xs text-[var(--color-text-muted)]">
                              Esta columna la calcula el sistema. Lo que traiga el archivo se ignora siempre;
                              el valor definitivo se recalcula en la auditoría previa.
                            </p>
                          </div>
                        ) : (
                          <>
                            <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
                              <Valor etiqueta="A · exportado" valor={celda.exportado_original} />
                              <Valor etiqueta="B · en el sistema" valor={celda.productivo_actual} />
                              <Valor etiqueta="C · en tu archivo" valor={celda.importado} />
                            </div>
                            <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-[var(--color-border)] pt-2">
                              <Valor
                                etiqueta="Quedará"
                                valor={estado.decision === 'PENDIENTE' ? celda.productivo_actual : estado.valor}
                                resaltado
                              />
                              <StatusBadge
                                label={DECISION_TEXTO[estado.decision]}
                                tone={estado.decision === 'PENDIENTE' ? 'danger' : 'neutral'}
                              />
                              {estado.manual && (
                                <span className="text-xs text-[var(--color-text-muted)]">decidido por ti</span>
                              )}
                            </div>

                            <div className="mt-2 flex flex-wrap gap-2">
                              {celda.importado !== null && (
                                <button
                                  type="button"
                                  onClick={() => decidir(fila, celda, 'ACEPTAR_IMPORTADO', celda.importado)}
                                  className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm"
                                >
                                  Usar el del archivo
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() =>
                                  decidir(fila, celda, 'CONSERVAR_PRODUCTIVO', celda.productivo_actual)
                                }
                                className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm"
                              >
                                Conservar el del sistema
                              </button>
                              {celda.exportado_original !== null && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    decidir(fila, celda, 'RESTAURAR_ORIGINAL', celda.exportado_original)
                                  }
                                  className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm"
                                >
                                  Volver al exportado
                                </button>
                              )}
                              {celda.exportado_original !== null && celda.importado === null && (
                                <button
                                  type="button"
                                  onClick={() => decidir(fila, celda, 'CONFIRMAR_BORRADO', null)}
                                  className="min-h-11 rounded-md border border-[var(--color-danger)] px-3 text-sm text-[var(--color-danger)]"
                                >
                                  Confirmar el borrado
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => setEditando(editando === k ? null : k)}
                                className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm"
                              >
                                Escribir otro valor
                              </button>
                              {onIrACelda && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    onIrACelda(fila.fila_propuesta.modelo ?? fila.modelo, celda.columna)
                                  }
                                  className="hidden min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm md:block"
                                >
                                  Ir al campo
                                </button>
                              )}
                            </div>

                            {editando === k && (
                              <form
                                className="mt-2 flex flex-wrap gap-2"
                                onSubmit={(e) => {
                                  e.preventDefault()
                                  const campo = e.currentTarget.elements.namedItem('correccion')
                                  const texto = campo instanceof HTMLInputElement ? campo.value : ''
                                  decidir(fila, celda, 'CORREGIR', texto.trim() === '' ? null : texto)
                                }}
                              >
                                <input
                                  name="correccion"
                                  aria-label={`Corregir ${celda.encabezado}`}
                                  defaultValue={estado.valor ?? ''}
                                  className="min-h-11 flex-1 rounded-md border border-[var(--color-border)] bg-transparent px-3 text-sm"
                                />
                                <button
                                  type="submit"
                                  className="min-h-11 rounded-md bg-[var(--color-info)] px-4 text-sm font-medium text-white"
                                >
                                  Guardar corrección
                                </button>
                              </form>
                            )}
                          </>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </article>
            ))}
          </div>

          <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t border-[var(--color-border)] bg-[var(--color-surface)] p-3">
            <button
              type="button"
              disabled={!puedeAplicar}
              onClick={aplicar}
              className="min-h-11 rounded-md bg-[var(--color-info)] px-4 text-sm font-medium text-white disabled:opacity-40"
            >
              Llevar a la auditoría previa
            </button>
            {!puedeAplicar && (
              <p className="text-sm text-[var(--color-danger)]" role="alert">
                {pendientesBloqueantes > 0 && `Quedan ${pendientesBloqueantes} conflicto(s) sin decidir. `}
                {filasSinResolver > 0 && `Quedan ${filasSinResolver} fila(s) con la identidad sin resolver. `}
                {filasIrrecuperables > 0 &&
                  `Hay ${filasIrrecuperables} fila(s) que hay que corregir en el archivo y volver a subirlo.`}
              </p>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function ResumenImportacionVista({
  analisis,
  pendientes,
}: {
  analisis: ImportAnalysis
  pendientes: number
}) {
  const { manifiesto, resumen } = analisis
  const tono: BadgeTone =
    manifiesto.contexto === 'EXPORTACION_VERIFICADA'
      ? 'success'
      : manifiesto.contexto === 'EXPORTACION_REGISTRADA'
        ? 'warning'
        : 'neutral'
  const etiqueta =
    manifiesto.contexto === 'EXPORTACION_VERIFICADA'
      ? 'Archivo verificado'
      : manifiesto.contexto === 'EXPORTACION_REGISTRADA'
        ? 'Archivo reconocido, metadata alterada'
        : 'Archivo sin exportación de origen'

  const cifras: { etiqueta: string; valor: number; alerta?: boolean }[] = [
    { etiqueta: 'Productos', valor: resumen.filas_leidas },
    // Un producto nuevo no genera celdas comparadas (no hay con qué), así que
    // sin esta cifra desaparecería del resumen sin dejar rastro.
    { etiqueta: 'Nuevos', valor: resumen.productos_nuevos },
    { etiqueta: 'Celdas comparadas', valor: resumen.celdas_comparadas },
    { etiqueta: 'Sin cambio', valor: resumen.celdas_sin_cambio },
    { etiqueta: 'Se aplican', valor: resumen.celdas_a_aplicar },
    { etiqueta: 'Borrados', valor: resumen.celdas_borrado_propuesto },
    { etiqueta: 'Conflictos', valor: resumen.celdas_conflicto, alerta: resumen.celdas_conflicto > 0 },
    { etiqueta: 'Sin decidir', valor: pendientes, alerta: pendientes > 0 },
    { etiqueta: 'Calculadas ignoradas', valor: resumen.celdas_calculadas_ignoradas },
  ]

  return (
    <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge label={etiqueta} tone={tono} />
        {manifiesto.exportado_por && (
          <span className="text-xs text-[var(--color-text-muted)]">
            Exportado por {manifiesto.exportado_por}
            {manifiesto.exportado_en && ` el ${new Date(manifiesto.exportado_en).toLocaleString('es')}`}
          </span>
        )}
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {cifras.map((c) => (
          <div key={c.etiqueta} className="rounded-md border border-[var(--color-border)] p-2 text-center">
            <dd
              className={`text-lg font-semibold ${c.alerta ? 'text-[var(--color-danger)]' : ''}`}
            >
              {c.valor.toLocaleString('es')}
            </dd>
            <dt className="text-xs text-[var(--color-text-muted)]">{c.etiqueta}</dt>
          </div>
        ))}
      </dl>

      {manifiesto.fuente_obsoleta && (
        <p className="mt-3 text-sm text-[var(--color-warning)]">
          El libro cambió desde que se exportó
          {manifiesto.procedencia_reconstruida
            ? `: ${manifiesto.operaciones_desde_la_exportacion.length} guardado(s) desde entonces.`
            : ' y el historial no explica cómo.'}{' '}
          <strong>No bloquea nada</strong>: lo que protege es la comparación celda a celda.
        </p>
      )}
      {manifiesto.metadata_discrepante &&
        manifiesto.detalles_discrepancia.map((detalle) => (
          <p key={detalle} className="mt-2 text-sm text-[var(--color-danger)]" role="alert">
            {detalle}
          </p>
        ))}
      {analisis.advertencias.map((mensaje) => (
        <p key={mensaje} className="mt-2 text-sm text-[var(--color-warning)]">
          {mensaje}
        </p>
      ))}
    </section>
  )
}
