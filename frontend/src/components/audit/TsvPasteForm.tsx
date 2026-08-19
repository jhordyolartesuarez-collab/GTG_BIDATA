import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as auditApi from '../../api/audit'
import { ErrorBanner } from '../feedback/StateViews'
import { StatusBadge } from '../common/StatusBadge'

export function TsvPasteForm({
  title,
  hint,
  onGenerarAuditoria,
  generando,
  onFilasParsed,
}: {
  title: string
  hint: string
  onGenerarAuditoria: (textoPegado: string) => void
  generando: boolean
  /** Se llama con las filas ya parseadas (columna_lógica -> valor) cada vez
   * que "Analizar encabezados" tiene éxito -- permite a la página mostrarlas
   * en ProductExcelGrid sin volver a parsear el TSV en el cliente. */
  onFilasParsed?: (filas: Record<string, string | null>[]) => void
}) {
  const [texto, setTexto] = useState('')
  const analizar = useMutation({
    mutationFn: (t: string) => auditApi.parseTsv(t),
    onSuccess: (data) => onFilasParsed?.(data.filas),
  })

  return (
    <div className="space-y-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
      <h2 className="font-semibold">{title}</h2>
      <p className="text-sm text-[var(--color-text-muted)]">{hint}</p>

      <textarea
        aria-label="Tabla pegada desde Excel"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        rows={8}
        placeholder={'Modelo\tSku\tDescripción Corta\t...\n...'}
        className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 font-mono text-xs"
      />

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={!texto.trim() || analizar.isPending}
          onClick={() => analizar.mutate(texto)}
          className="min-h-11 rounded-md border border-[var(--color-info)] px-4 py-2 text-sm font-medium text-[var(--color-info)] disabled:opacity-60"
        >
          {analizar.isPending ? 'Analizando…' : 'Analizar encabezados'}
        </button>
        <button
          type="button"
          disabled={!texto.trim() || generando}
          onClick={() => onGenerarAuditoria(texto)}
          className="min-h-11 rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          {generando ? 'Generando auditoría…' : 'Generar auditoría previa'}
        </button>
      </div>

      {analizar.isError && <ErrorBanner error={analizar.error} />}

      {analizar.data && (
        <div className="space-y-2 rounded-md border border-[var(--color-border)] p-3 text-sm">
          <p>
            Filas detectadas: <strong>{analizar.data.cantidad_filas}</strong> ({analizar.data.filas_vacias}{' '}
            vacías descartadas)
          </p>

          <div>
            <p className="font-medium">Encabezados reconocidos</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {analizar.data.encabezados_reconocidos.map((h) => (
                <StatusBadge key={h} label={h} tone="success" />
              ))}
            </div>
          </div>

          {analizar.data.encabezados_desconocidos.length > 0 && (
            <div>
              <p className="font-medium">Encabezados desconocidos (se ignorarán)</p>
              <div className="mt-1 flex flex-wrap gap-1">
                {analizar.data.encabezados_desconocidos.map((h) => (
                  <StatusBadge key={h} label={h} tone="warning" />
                ))}
              </div>
            </div>
          )}

          {analizar.data.encabezados_duplicados.length > 0 && (
            <div>
              <p className="font-medium">Encabezados duplicados</p>
              <div className="mt-1 flex flex-wrap gap-1">
                {analizar.data.encabezados_duplicados.map((h) => (
                  <StatusBadge key={h} label={h} tone="danger" />
                ))}
              </div>
            </div>
          )}

          {analizar.data.columnas_calculadas_recibidas.length > 0 && (
            <p className="rounded-md bg-[var(--color-calculated-bg)] p-2 text-[var(--color-calculated)]">
              Columnas calculadas recibidas ({analizar.data.columnas_calculadas_recibidas.join(', ')}): serán
              ignoradas, la aplicación siempre las recalcula.
            </p>
          )}

          {analizar.data.encabezados_criticos_faltantes.length > 0 && (
            <p className="rounded-md bg-[var(--color-danger-bg)] p-2 text-[var(--color-danger)]">
              Faltan columnas críticas: {analizar.data.encabezados_criticos_faltantes.join(', ')}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
