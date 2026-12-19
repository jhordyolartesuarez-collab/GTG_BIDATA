// El Excel de packings (DESCARGA CONTENEDORES) se sube desde cualquier lado, también desde el celular (2026-12-19).
// Una sola tarjeta para Control Packing UL y Fichas TOGroup: los dos leen el mismo archivo. Solo administradores.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { importarExcelImportaciones } from '../../api/fotosFuentes'
import { ErrorBanner } from '../../components/feedback/StateViews'
import { fechaCorta, numero } from '../operaciones/comun'
import { RutaConfigCard } from './RutaConfigCard'

const CLAVE = ['togroup-packing-source']

export function ArchivoPackings() {
  const queryClient = useQueryClient()
  const archivo = useQuery({ queryKey: CLAVE, queryFn: ({ signal }) => api.packingSource(signal) })
  const subir = useMutation({
    mutationFn: (f: File) => importarExcelImportaciones(f),
    // Cambian el tablero, los modelos de cada packing, operaciones… todo sale de ese archivo.
    onSuccess: () => queryClient.invalidateQueries(),
  })
  const r = subir.data
  const cambiaron = r ? Object.keys(r.cambios).length : 0

  return (
    <section className="rounded-md border border-[var(--color-border)] p-3 text-sm" aria-label="Archivo de packings">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="mr-auto min-w-0">
          <h2 className="font-semibold">Archivo de packings</h2>
          <p className="text-xs text-[var(--color-text-muted)]">
            {archivo.data && !archivo.data.existe ? '⚠️ No hay ningún Excel: sube el de descarga de contenedores.'
              : archivo.data?.archivo_de ? `GTG usa el Excel del ${fechaCorta(archivo.data.archivo_de)} ${archivo.data.archivo_de.slice(0, 4)}.`
                : 'El Excel de descarga de contenedores.'}
          </p>
        </div>
        <label className="btn-primary inline-flex cursor-pointer items-center" aria-busy={subir.isPending}>
          {subir.isPending ? 'Subiendo…' : 'Subir Excel'}
          {/* Con el tipo además de la extensión: en algunos celulares, solo con «.xlsx» el archivo sale en gris. */}
          <input
            type="file" className="sr-only" disabled={subir.isPending}
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) subir.mutate(f)
            }}
          />
        </label>
      </div>
      {subir.error && <div className="mt-2"><ErrorBanner error={subir.error} /></div>}
      {r && (
        <p role="status" className="mt-2 text-[var(--color-success)]">
          Listo: {numero(r.packings)} packings{r.nuevos != null && `, ${numero(r.nuevos)} productos NEW`}.{' '}
          {cambiaron === 0 ? 'Sin cambios en los packings.' : cambiaron === 1 ? 'Cambió 1 packing.' : `Cambiaron ${cambiaron} packings.`}
          {r.nuevos === null && ' No trae la columna NEW: GTG toma como nuevos los que no están en la base.'}
        </p>
      )}
      <div className="mt-2">
        <RutaConfigCard
          titulo="Usar un archivo de esta PC"
          loadingLabel="Consultando la ruta configurada…"
          tipo="archivo"
          inputId="togroup-packing-ruta"
          inputLabel="Ruta nueva (archivo .xlsx, local o UNC)"
          queryKey={CLAVE}
          queryFn={api.packingSource}
          mutationFn={api.guardarPackingSource}
        />
      </div>
    </section>
  )
}
