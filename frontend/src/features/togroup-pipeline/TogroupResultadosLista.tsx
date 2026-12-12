import { Fragment, useEffect, useRef } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { usePantallaAngosta } from '../../hooks/usePantallaAngosta'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { AuditoriaForm } from './AuditoriaForm'
import { CorreccionForm } from './CorreccionForm'
import { Celda, ESTADO_ITEM, nombreModeloIa, TONOS, useNombreIa } from './togroupPipelineShared'
import type { TogroupBatchItem } from '../../types/api'
import { ListaViva } from '../../components/common/ListaViva'

interface Mutacion<TVar> {
  mutate: (variables: TVar) => void
  isPending: boolean
  variables: TVar | undefined
}

interface Props {
  batchId: string
  items: TogroupBatchItem[]
  //: Código a resaltar/scrollear al cargar (viene de `?item=` en la URL --
  //: click en la notificación de un item puntual, ver TogroupPipelinePage).
  itemDestacado?: string | null
  versionAutorizada: string | null
  copilotOcupado: boolean
  seleccionados: Set<string>
  onToggleSeleccionado: (codigo: string, marcado: boolean) => void
  elegiblesParaEncolar: string[]
  onSeleccionarTodos: (marcado: boolean) => void
  onVerFuentes: (codigo: string) => void
  onVerPrompt: (codigo: string) => void
  enviarACopilot: Mutacion<string>
  onEnviarACopilot: (codigo: string) => void
  prepararConVersion: Mutacion<string>
  onPrepararConVersion: (codigo: string) => void
  onReprocesar: (codigo: string) => void
  enviarAGrilla: Mutacion<TogroupBatchItem[]>
  onEnviarAGrilla: (item: TogroupBatchItem) => void
  reintentarManual: Mutacion<string>
  onReintentarManual: (codigo: string) => void
}

/** Estado derivado por item, calculado UNA sola vez y compartido por la
 * tabla y las tarjetas -- nunca pueden mostrar botones distintos para el
 * mismo item porque ambas leen de acá. */
function calcularFila(
  it: TogroupBatchItem,
  versionAutorizada: string | null,
  enviarACopilot: Mutacion<string>,
  prepararConVersion: Mutacion<string>,
  enviarAGrilla: Mutacion<TogroupBatchItem[]>,
  reintentarManual: Mutacion<string>,
) {
  const puedeVerFuentes = it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado
  const versionOk = versionAutorizada != null && it.prompt_version === versionAutorizada
  const puedeEnviar = it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado && versionOk
  const puedePreparar =
    it.estado === 'ESPERANDO_COPILOT' && versionAutorizada != null && !versionOk &&
    it.copilot_intentos === 0 && !it.copilot_envio_registrado
  //: ESPERANDO_AUDITORIA con copilot_error: `_conducir_reanudacion_auditoria`
  //: no pudo reabrir el chat (p. ej. el usuario lo cerró/borró a mitad de la
  //: auditoría) y dejó el item ahí para reintentar sobre esa MISMA
  //: conversación muerta -- sin esto el motivo real quedaba oculto y solo se
  //: veía la pregunta repetirse (reportado 2026-09-18).
  const tieneError =
    it.estado === 'ERROR' || it.estado === 'ERROR_REQUIERE_REVISION' ||
    (it.estado === 'ESPERANDO_AUDITORIA' && Boolean(it.copilot_error))
  const puedeReprocesar = it.estado === 'ERROR' && Boolean(it.respuesta_cruda_copilot)
  //: Recuperación manual (2026-09-16): ERROR_REQUIERE_REVISION siempre, o
  //: ESPERANDO_AUDITORIA/ERROR con conversación asociada -- el chat de
  //: Copilot puede quedar inservible (cerrado/borrado por el usuario) y
  //: entonces ni responder la auditoría ni corregir avanzan nunca (mismo
  //: error repetido en bucle, reportado 2026-09-18). Nunca automática, exige
  //: este clic explícito (ver copilotReintentarManual).
  const puedeReintentar =
    it.estado === 'ERROR_REQUIERE_REVISION' ||
    ((it.estado === 'ESPERANDO_AUDITORIA' || it.estado === 'ERROR') && Boolean(it.copilot_chat_url))
  //: Corrección manual (2026-09-18): solo desde ERROR con conversación
  //: confirmada -- a diferencia de puedeReintentar, acá SÍ hubo respuesta
  //: real de Copilot, solo mal formada (ver CorreccionForm).
  const puedeCorregir = it.estado === 'ERROR' && Boolean(it.copilot_chat_url)
  const puedeEnviarAGrilla = it.estado === 'LISTO'
  //: Con Gemini puede no ser el modelo elegido sino el de respaldo. Solo si ya respondió: antes es una intención.
  const escritaPor = it.respuesta_cruda_copilot && it.perfil_copilot ? nombreModeloIa(it.perfil_copilot) : null
  const preparandoEsteItem = prepararConVersion.isPending && prepararConVersion.variables === it.codigo_ingresado
  const enviandoEsteItem = enviarACopilot.isPending && enviarACopilot.variables === it.codigo_ingresado
  const enviandoEsteAGrilla =
    enviarAGrilla.isPending && enviarAGrilla.variables?.length === 1 &&
    enviarAGrilla.variables[0].codigo_ingresado === it.codigo_ingresado
  const reintentandoEsteItem = reintentarManual.isPending && reintentarManual.variables === it.codigo_ingresado
  return {
    it, puedeVerFuentes, puedeEnviar, puedePreparar, tieneError, puedeReprocesar, puedeReintentar, puedeCorregir,
    puedeEnviarAGrilla, escritaPor, preparandoEsteItem, enviandoEsteItem, enviandoEsteAGrilla, reintentandoEsteItem,
  }
}

type Fila = ReturnType<typeof calcularFila>

/** Fase 2026-09-15: la ventana en celular quedaba descuadrada (tabla de 19
 * columnas con scroll horizontal forzado). Nunca puede mostrar menos datos
 * que la versión de escritorio (pedido explícito) -- por eso ambas vistas
 * leen del mismo array `filas`, calculado una sola vez más abajo, en vez de
 * tener su propia lógica de qué botón mostrar. Se elige UNA vista con
 * `usePantallaAngosta` (nunca las dos en el DOM a la vez): además de evitar
 * el doble scroll, evita nombres accesibles duplicados ("Ver fuentes",
 * "Enviar a Copilot", ...) que romperían cualquier query por rol+nombre.
 *
 * Fase 2026-09-17: breakpoint propio, mucho más alto que el default de
 * `usePantallaAngosta` (768px) -- medido en vivo, la tabla de 19 columnas
 * sigue forzando scroll horizontal y columnas de una palabra por línea
 * incluso a 1600px de ancho disponible (Especificaciones/Observación
 * empujan la tabla a >2100px). Por debajo de este breakpoint, tarjetas. */
const BREAKPOINT_TABLA_PX = 2000
export function TogroupResultadosLista(props: Props) {
  const {
    batchId, items, itemDestacado, versionAutorizada, copilotOcupado,
    seleccionados, onToggleSeleccionado, elegiblesParaEncolar, onSeleccionarTodos,
    onVerFuentes, onVerPrompt,
    enviarACopilot, onEnviarACopilot,
    prepararConVersion, onPrepararConVersion,
    onReprocesar,
    enviarAGrilla, onEnviarAGrilla,
    reintentarManual, onReintentarManual,
  } = props

  const angosta = usePantallaAngosta(BREAKPOINT_TABLA_PX)
  const confirm = useConfirm()
  const ia = useNombreIa()
  const abrirUbicacion = useMutation({
    mutationFn: (codigo: string) => api.abrirUbicacionFuentes(batchId, codigo),
  })
  const filas = items.map((it) =>
    calcularFila(it, versionAutorizada, enviarACopilot, prepararConVersion, enviarAGrilla, reintentarManual),
  )

  const refDestacada = useRef<HTMLElement | null>(null)
  useEffect(() => {
    if (itemDestacado) refDestacada.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [itemDestacado, angosta])
  const asignarRefSiEsDestacada = (codigo: string) => (el: HTMLElement | null) => {
    if (codigo === itemDestacado) refDestacada.current = el
  }

  const seleccionCasilla = (f: Fila) =>
    f.puedeEnviar && (
      <input
        type="checkbox"
        aria-label={`Seleccionar ${f.it.codigo_ingresado} para encolar`}
        checked={seleccionados.has(f.it.codigo_ingresado)}
        onChange={(e) => onToggleSeleccionado(f.it.codigo_ingresado, e.target.checked)}
      />
    )

  const fuentesBotones = (f: Fila) =>
    f.puedeVerFuentes ? (
      <div className="flex flex-wrap gap-1">
        <button
          type="button"
          className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
          onClick={() => onVerFuentes(f.it.codigo_ingresado)}
        >
          Ver fuentes
        </button>
        <button
          type="button"
          className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
          onClick={() => onVerPrompt(f.it.codigo_ingresado)}
        >
          Ver prompt
        </button>
        <button
          type="button"
          className={`rounded-md border border-[var(--color-border)] px-2 py-1 text-xs ${abrirUbicacion.isPending && abrirUbicacion.variables === f.it.codigo_ingresado ? 'button-loading' : ''}`}
          title="Abre el Explorador de Windows en la PC servidora, con el archivo fuente seleccionado."
          onClick={() => abrirUbicacion.mutate(f.it.codigo_ingresado)}
        >
          Abrir ubicación de archivos fuente
        </button>
        {abrirUbicacion.isError && abrirUbicacion.variables === f.it.codigo_ingresado && (
          <span role="alert" className="text-xs text-[var(--color-danger)]">{abrirUbicacion.error.message}</span>
        )}
      </div>
    ) : (
      <em className="text-xs text-[var(--color-text-muted)]">—</em>
    )

  const accionesBotones = (f: Fila) => (
    <>
      {f.puedeEnviar && (
        <button
          type="button"
          className={`rounded-md bg-[var(--color-info)] px-2 py-1 text-xs font-semibold text-white disabled:opacity-50 ${f.enviandoEsteItem ? 'button-loading' : ''}`}
          disabled={copilotOcupado || enviarACopilot.isPending}
          title={`Prompt versión ${f.it.prompt_version ?? '?'}`}
          onClick={async () => {
            if (
              await confirm(
                `¿Enviar el prompt preparado de "${f.it.codigo_ingresado}" (${f.it.modelo_resuelto}) a ${ia}? ` +
                  'Esto abre una conversación nueva y envía el mensaje de verdad.',
                { tono: 'danger' },
              )
            ) {
              onEnviarACopilot(f.it.codigo_ingresado)
            }
          }}
        >
          {f.enviandoEsteItem ? 'Enviando…' : `Enviar a ${ia}`}
        </button>
      )}
      {f.puedePreparar && (
        <button
          type="button"
          className={`rounded-md border border-[var(--color-border)] px-2 py-1 text-xs ${f.preparandoEsteItem ? 'button-loading' : ''}`}
          disabled={prepararConVersion.isPending}
          title={`Recalcula las fuentes y fija la plantilla ${versionAutorizada}. No envía nada a Copilot.`}
          onClick={() => onPrepararConVersion(f.it.codigo_ingresado)}
        >
          {f.preparandoEsteItem ? 'Preparando…' : `Preparar con plantilla ${versionAutorizada}`}
        </button>
      )}
      {f.puedeReprocesar && (
        <button
          type="button"
          className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
          onClick={() => onReprocesar(f.it.codigo_ingresado)}
        >
          Reprocesar respuesta guardada
        </button>
      )}
      {f.puedeEnviarAGrilla && (
        <button
          type="button"
          className={`rounded-md border border-[var(--color-border)] px-2 py-1 text-xs disabled:opacity-50 ${f.enviandoEsteAGrilla ? 'button-loading' : ''}`}
          disabled={enviarAGrilla.isPending}
          title="Precarga en /productos-grilla los campos que Copilot completó. No guarda nada."
          onClick={() => onEnviarAGrilla(f.it)}
        >
          {f.enviandoEsteAGrilla ? 'Enviando…' : 'Enviar a grilla'}
        </button>
      )}
      {f.it.copilot_envio_registrado && f.it.estado !== 'LISTO' && (
        <p className="mt-1 text-xs text-[var(--color-text-muted)]">
          Ya tuvo un envío: no se reenvía automáticamente.
        </p>
      )}
      {!f.puedeEnviar && !f.puedePreparar && !f.puedeReprocesar && !f.puedeEnviarAGrilla && (
        <em className="text-xs text-[var(--color-text-muted)]">—</em>
      )}
    </>
  )

  const errorCelda = (f: Fila) => (
    <>
      {f.tieneError && f.it.respuesta_cruda_copilot && (
        <details className="text-xs">
          <summary className="cursor-pointer text-[var(--color-danger)]">
            {f.it.copilot_error ?? 'Ver error'}
          </summary>
          <pre className="mt-1 max-h-32 max-w-xs overflow-auto whitespace-pre-wrap rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2">
            {f.it.respuesta_cruda_copilot}
          </pre>
        </details>
      )}
      {f.tieneError && !f.it.respuesta_cruda_copilot && f.it.copilot_error && (
        <span className="text-xs text-[var(--color-danger)]">{f.it.copilot_error}</span>
      )}
      {f.puedeReintentar && (
        <button
          type="button"
          className={`mt-1 block rounded-md border border-[var(--color-danger)] px-2 py-1 text-xs text-[var(--color-danger)] disabled:opacity-50 ${f.reintentandoEsteItem ? 'button-loading' : ''}`}
          disabled={reintentarManual.isPending}
          title="Abandona la conversación actual de Copilot (por ejemplo si se cerró o se borró a mitad de una auditoría) y habilita un envío nuevo desde cero, en un chat nuevo, con el mismo prompt original."
          onClick={async () => {
            if (
              await confirm(
                `¿Reintentar "${f.it.codigo_ingresado}" manualmente? Esto ABANDONA la conversación actual de ` +
                  'Copilot (si había una auditoría pendiente, se pierde) y la reemplaza por una nueva con el ' +
                  'mismo prompt original. Si el mensaje anterior SÍ había llegado a Copilot, puede generar un ' +
                  'envío duplicado. Nunca se hace solo.',
                { tono: 'danger' },
              )
            ) {
              onReintentarManual(f.it.codigo_ingresado)
            }
          }}
        >
          {f.reintentandoEsteItem ? 'Reintentando…' : 'Reintentar manualmente (chat nuevo)'}
        </button>
      )}
      {!f.tieneError && !f.puedeReintentar && <em className="text-xs text-[var(--color-text-muted)]">—</em>}
    </>
  )

  if (angosta) {
    return (
      <ul className="space-y-3" data-testid="togroup-resultados-tarjetas">
        <li>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              aria-label="Seleccionar todos los elegibles"
              checked={elegiblesParaEncolar.length > 0 && seleccionados.size === elegiblesParaEncolar.length}
              disabled={elegiblesParaEncolar.length === 0}
              onChange={(e) => onSeleccionarTodos(e.target.checked)}
            />
            Seleccionar todos los elegibles
          </label>
        </li>
        {filas.map((f) => {
          const info = ESTADO_ITEM[f.it.estado]
          return (
            <li
              key={f.it.codigo_ingresado}
              ref={asignarRefSiEsDestacada(f.it.codigo_ingresado)}
              className={`space-y-2 rounded-lg border p-3 text-sm ${
                f.it.codigo_ingresado === itemDestacado
                  ? 'border-[var(--color-info)] bg-[var(--color-info-bg)]'
                  : 'border-[var(--color-border)] bg-[var(--color-surface)]'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  {seleccionCasilla(f)}
                  <span className="font-mono font-semibold">{f.it.codigo_ingresado}</span>
                </div>
                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${TONOS[info.tono]}`}
                  title={f.it.observacion_resolucion ?? undefined}
                >
                  {info.icono} {f.it.estado_copilot}
                </span>
              </div>
              {(f.tieneError || f.puedeReintentar) && <div>{errorCelda(f)}</div>}
              <details open={f.it.codigo_ingresado === itemDestacado}>
                <summary className="cursor-pointer text-xs font-semibold">
                  Ver detalle{f.it.modelo_resuelto ? ` · ${f.it.modelo_resuelto}` : ''}
                </summary>
                <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 gap-y-1 text-xs">
                <dt className="text-[var(--color-text-muted)]">SKU</dt>
                <dd className="font-mono"><Celda texto={f.it.sku_ingresado} /></dd>
                <dt className="text-[var(--color-text-muted)]">Modelo</dt>
                <dd className="font-mono">{f.it.modelo_resuelto ?? '—'}</dd>
                <dt className="text-[var(--color-text-muted)]">Descripción</dt>
                <dd><Celda texto={f.it.descripcion} /></dd>
                <dt className="text-[var(--color-text-muted)]">Estado scraping</dt>
                <dd title={f.it.observacion_resolucion ?? undefined}>{f.it.estado_scraping}</dd>
                <dt className="text-[var(--color-text-muted)]">Fuentes</dt>
                <dd>{fuentesBotones(f)}</dd>
                <dt className="text-[var(--color-text-muted)]">Especificaciones</dt>
                <dd><Celda texto={f.it.especificaciones} /></dd>
                <dt className="text-[var(--color-text-muted)]">Aplicación</dt>
                <dd><Celda texto={f.it.aplicacion} /></dd>
                <dt className="text-[var(--color-text-muted)]">Recomendación</dt>
                <dd><Celda texto={f.it.recomendacion} /></dd>
                <dt className="text-[var(--color-text-muted)]">Observación</dt>
                <dd><Celda texto={f.it.observacion} /></dd>
                <dt className="text-[var(--color-text-muted)]">Accesorios</dt>
                <dd><Celda texto={f.it.accesorios} /></dd>
                <dt className="text-[var(--color-text-muted)]">Empaque</dt>
                <dd><Celda texto={f.it.empaque} /></dd>
                <dt className="text-[var(--color-text-muted)]">Medida</dt>
                <dd><Celda texto={f.it.medida} /></dd>
                <dt className="text-[var(--color-text-muted)]">Peso</dt>
                <dd><Celda texto={f.it.peso} /></dd>
                {f.escritaPor && (
                  <>
                    <dt className="text-[var(--color-text-muted)]">Escrita por</dt>
                    <dd>{f.escritaPor}</dd>
                  </>
                )}
                <dt className="text-[var(--color-text-muted)]">Auditoría pendiente</dt>
                <dd>
                  {f.it.estado === 'ESPERANDO_AUDITORIA' || f.it.pregunta_auditoria ? (
                    <span title={f.it.pregunta_auditoria ?? undefined}>Sí</span>
                  ) : (
                    <em className="text-[var(--color-text-muted)]">No</em>
                  )}
                </dd>
                </dl>
              </details>
              <div className="flex flex-wrap gap-2">{accionesBotones(f)}</div>
              {f.it.estado === 'ESPERANDO_AUDITORIA' && <AuditoriaForm batchId={batchId} item={f.it} />}
              {f.puedeCorregir && <CorreccionForm batchId={batchId} item={f.it} />}
            </li>
          )
        })}
      </ul>
    )
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1000px] text-sm">
        <thead>
          <tr className="text-left text-[var(--color-text-muted)]">
            <th className="p-2">
              <input
                type="checkbox"
                aria-label="Seleccionar todos los elegibles"
                checked={elegiblesParaEncolar.length > 0 && seleccionados.size === elegiblesParaEncolar.length}
                disabled={elegiblesParaEncolar.length === 0}
                onChange={(e) => onSeleccionarTodos(e.target.checked)}
              />
            </th>
            <th className="p-2">Código ingresado</th>
            <th className="p-2">SKU</th>
            <th className="p-2">Modelo</th>
            <th className="p-2">Descripción</th>
            <th className="p-2">Estado scraping</th>
            <th className="p-2">Estado {ia}</th>
            <th className="p-2">Fuentes</th>
            <th className="p-2">Especificaciones</th>
            <th className="p-2">Aplicación</th>
            <th className="p-2">Recomendación</th>
            <th className="p-2">Observación</th>
            <th className="p-2">Accesorios</th>
            <th className="p-2">Empaque</th>
            <th className="p-2">Medida</th>
            <th className="p-2">Peso</th>
            <th className="p-2">Auditoría pendiente</th>
            <th className="p-2">Error</th>
            <th className="p-2">Acciones</th>
          </tr>
        </thead>
        <ListaViva como="tbody">
          {filas.map((f) => {
            const info = ESTADO_ITEM[f.it.estado]
            return (
              <Fragment key={f.it.codigo_ingresado}>
                <tr
                  ref={asignarRefSiEsDestacada(f.it.codigo_ingresado)}
                  className={`border-t border-[var(--color-border)] ${
                    f.it.codigo_ingresado === itemDestacado ? 'bg-[var(--color-info-bg)]' : ''
                  }`}
                >
                  <td className="p-2">{seleccionCasilla(f)}</td>
                  <td className="p-2 font-mono">{f.it.codigo_ingresado}</td>
                  <td className="p-2 font-mono"><Celda texto={f.it.sku_ingresado} /></td>
                  <td className="p-2 font-mono">{f.it.modelo_resuelto ?? '—'}</td>
                  <td className="p-2"><Celda texto={f.it.descripcion} /></td>
                  <td className="p-2">
                    <span className="text-xs" title={f.it.observacion_resolucion ?? undefined}>
                      {f.it.estado_scraping}
                    </span>
                  </td>
                  <td className="p-2">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${TONOS[info.tono]}`}
                      title={f.it.observacion_resolucion ?? undefined}
                    >
                      {info.icono} {f.it.estado_copilot}
                    </span>
                    {f.escritaPor && (
                      <span className="mt-1 block text-xs text-[var(--color-text-muted)]">
                        Escrita por {f.escritaPor}
                      </span>
                    )}
                  </td>
                  <td className="p-2">{fuentesBotones(f)}</td>
                  <td className="p-2"><Celda texto={f.it.especificaciones} /></td>
                  <td className="p-2"><Celda texto={f.it.aplicacion} /></td>
                  <td className="p-2"><Celda texto={f.it.recomendacion} /></td>
                  <td className="p-2"><Celda texto={f.it.observacion} /></td>
                  <td className="p-2"><Celda texto={f.it.accesorios} /></td>
                  <td className="p-2"><Celda texto={f.it.empaque} /></td>
                  <td className="p-2"><Celda texto={f.it.medida} /></td>
                  <td className="p-2"><Celda texto={f.it.peso} /></td>
                  <td className="p-2">
                    {f.it.estado === 'ESPERANDO_AUDITORIA' || f.it.pregunta_auditoria ? (
                      <span className="text-xs" title={f.it.pregunta_auditoria ?? undefined}>Sí</span>
                    ) : (
                      <em className="text-xs text-[var(--color-text-muted)]">No</em>
                    )}
                  </td>
                  <td className="p-2">{errorCelda(f)}</td>
                  <td className="p-2">{accionesBotones(f)}</td>
                </tr>
                {f.it.estado === 'ESPERANDO_AUDITORIA' && <AuditoriaForm batchId={batchId} item={f.it} />}
                {f.puedeCorregir && <CorreccionForm batchId={batchId} item={f.it} />}
              </Fragment>
            )
          })}
        </ListaViva>
      </table>
    </div>
  )
}
