import { useState, type ReactNode } from 'react'
import { useIsMutating, useMutation } from '@tanstack/react-query'
import type { AuditPreviewResult } from '../../api/audit'
import type { ColumnChange, ProductAuditDetail } from '../../types/api'
import { ErrorBanner } from '../feedback/StateViews'
import { AuditPreviewPanel } from './AuditPreviewPanel'
import { GUARDADO_REAL_KEY } from './CommitPanel'
import { DryRunPanel } from './DryRunPanel'

type Filas = Record<string, string | null>[]

interface Props {
  auditoria: AuditPreviewResult
  /** Las filas que se auditaron, en el mismo orden que `detalle`. */
  obtenerFilas: () => Filas | Promise<Filas>
  /** El MISMO preview que produjo `auditoria` (add, edit o hybrid). */
  auditar: (filas: Filas) => Promise<AuditPreviewResult>
  /** Filtro de la página: solo cambia lo que se ve, nunca lo que se guarda. */
  visible?: (detail: ProductAuditDetail) => boolean
  onFocusChange?: (detail: ProductAuditDetail, cambio?: ColumnChange) => void
  onViewTechnicalSheet?: (detail: ProductAuditDetail) => void
  /** Tras un guardado real: `indice_original` de lo que entró en él. */
  onCommitted?: (indicesGuardados: number[]) => void
}

/** Con Campo/Valor incompleto se puede elegir, pero `CommitPanel` sigue
 * exigiendo escribir REVISADO. Ningún otro bloqueante se puede marcar. */
function esElegible(d: ProductAuditDetail): boolean {
  return d.clasificacion !== 'SIN_CAMBIOS' && (d.puede_guardarse || Boolean(d.bloqueado_solo_por_campo_valor))
}

/** Auditoría previa + guardado, eligiendo qué productos se guardan.
 *
 * El preview es INMUTABLE y el guardado nunca acepta datos nuevos: por eso un
 * subconjunto no se filtra al guardar, se vuelve a auditar solo lo marcado y se
 * guarda ESE preview. Con todo marcado se usa la auditoría original. */
export function AuditSelectionPanel(props: Props) {
  // Auditoría nueva = selección nueva.
  return <Contenido key={props.auditoria.previewId} {...props} />
}

function Contenido({
  auditoria, obtenerFilas, auditar, visible, onFocusChange, onViewTechnicalSheet, onCommitted,
}: Props) {
  const { resumen, detalle } = auditoria.data
  const elegibles = detalle.filter(esElegible)
  const conCambios = detalle.filter((d) => d.clasificacion !== 'SIN_CAMBIOS').length
  const haySeleccion = detalle.length > 1 && elegibles.length > 0

  const [marcados, setMarcados] = useState(
    () => new Set(elegibles.filter((d) => d.puede_guardarse).map((d) => d.indice_original)),
  )
  const [guardado, setGuardado] = useState(false)
  const guardando = useIsMutating({ mutationKey: GUARDADO_REAL_KEY }) > 0

  const parcial = useMutation({
    mutationFn: async (indices: number[]) => {
      const filas = await obtenerFilas()
      if (filas.length !== detalle.length) {
        throw new Error('Los datos ya no coinciden con esta auditoría. Genérala de nuevo.')
      }
      return auditar(indices.map((i) => filas[i - 1]))
    },
  })

  const completo =
    !haySeleccion ||
    (marcados.size === elegibles.length && (resumen.puede_guardarse || Boolean(resumen.requiere_revision)))
  const aGuardar = completo ? auditoria : parcial.data
  const fija = guardado || guardando || parcial.isPending

  function cambiar(siguiente: Set<number>) {
    parcial.reset() // lo preparado correspondía a la selección anterior
    setMarcados(siguiente)
  }

  function alternar(d: ProductAuditDetail) {
    const siguiente = new Set(marcados)
    if (!siguiente.delete(d.indice_original)) siguiente.add(d.indice_original)
    cambiar(siguiente)
  }

  const alcance = visible ? elegibles.filter(visible) : elegibles
  let barra: ReactNode = null
  if (haySeleccion) {
    barra = (
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        <span role="status">
          Se guardarán <strong>{marcados.size} de {conCambios}</strong> producto(s) con cambios.
        </span>
        <button
          type="button"
          disabled={fija}
          onClick={() => cambiar(new Set([...marcados, ...alcance.map((d) => d.indice_original)]))}
          className="min-h-11 text-[var(--color-info)] underline disabled:opacity-60"
        >
          {visible ? 'Marcar los que se ven' : 'Marcar todos'}
        </button>
        <button
          type="button"
          disabled={fija}
          onClick={() => {
            const fuera = new Set(alcance.map((d) => d.indice_original))
            cambiar(new Set([...marcados].filter((i) => !fuera.has(i))))
          }}
          className="min-h-11 text-[var(--color-info)] underline disabled:opacity-60"
        >
          {visible ? 'Desmarcar los que se ven' : 'Desmarcar todos'}
        </button>
        {visible && (
          <span className="text-[var(--color-text-muted)]">
            El filtro solo cambia lo que ves, no lo que se guarda.
          </span>
        )}
      </div>
    )
  }

  return (
    <>
      <AuditPreviewPanel
        preview={visible ? { ...auditoria.data, detalle: detalle.filter(visible) } : auditoria.data}
        onFocusChange={onFocusChange}
        onViewTechnicalSheet={onViewTechnicalSheet}
        seleccion={haySeleccion ? { barra, marcados, esElegible, alternar, fija } : undefined}
      />

      {!completo && !parcial.data && (
        <div className="card-surface space-y-2">
          <p className="text-sm text-[var(--color-text-muted)]">
            {marcados.size === 0
              ? 'Marca al menos un producto para poder guardar.'
              : 'Antes de guardar se vuelve a auditar solo lo marcado. Lo demás no se toca.'}
          </p>
          <button
            type="button"
            disabled={marcados.size === 0 || parcial.isPending}
            aria-busy={parcial.isPending}
            onClick={() => parcial.mutate([...marcados].sort((a, b) => a - b))}
            className="btn-primary"
          >
            {parcial.isPending ? 'Auditando lo marcado…' : `Continuar con ${marcados.size} de ${conCambios}`}
          </button>
          {parcial.isError && <ErrorBanner error={parcial.error} />}
        </div>
      )}

      {!completo && parcial.data && (
        <AuditPreviewPanel preview={parcial.data.data} titulo="Lo que se va a guardar" />
      )}

      {aGuardar && (
        <DryRunPanel
          key={aGuardar.previewId}
          previewId={aGuardar.previewId}
          puedeGuardarse={aGuardar.data.resumen.puede_guardarse}
          requiereRevision={aGuardar.data.resumen.requiere_revision}
          productos={aGuardar.data.resumen.total_recibidos}
          celdas={aGuardar.data.resumen.celdas_modificadas}
          onCommitted={() => {
            setGuardado(true)
            onCommitted?.(completo ? detalle.map((d) => d.indice_original) : [...marcados])
          }}
        />
      )}
    </>
  )
}
