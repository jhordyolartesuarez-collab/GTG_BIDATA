import * as api from '../../api/togroupPipeline'
import { RutaConfigCard } from './RutaConfigCard'
import { useAuth } from '../auth/AuthContext'

interface PackingPrefijoNumeroProps {
  prefijo: string
  numero: string
  onPrefijoChange: (v: string) => void
  onNumeroChange: (v: string) => void
  disabled?: boolean
}

/** Campos prefijo/número de un packing + la card de configuración del Excel
 * de contenedores -- compartido entre `TogroupPipelinePage` (arma un lote) y
 * `FotosFuentesPage` (lista modelos NEW para capturar fuentes). Ambos leen
 * el mismo archivo configurado acá, así que la ruta es una sola. */
export function PackingPrefijoNumero({
  prefijo, numero, onPrefijoChange, onNumeroChange, disabled,
}: PackingPrefijoNumeroProps) {
  const { user } = useAuth()
  return (
    <>
      <div className="flex flex-wrap gap-4">
        <label className="text-sm">
          Prefijo (ej. P2026)
          <input
            type="text"
            className="mt-1 block w-32 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5"
            value={prefijo}
            onChange={(e) => onPrefijoChange(e.target.value)}
            disabled={disabled}
          />
        </label>
        <label className="text-sm">
          Número (ej. 55)
          <input
            type="number"
            className="mt-1 block w-24 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1.5"
            value={numero}
            onChange={(e) => onNumeroChange(e.target.value)}
            disabled={disabled}
          />
        </label>
      </div>
      {/* Opción de administración -- CONTROL_CALIDAD comparte esta pantalla
          (fotos-fuentes) pero nunca configura de dónde sale el catálogo de
          packings. El backend ya la protege con require_admin; esto además
          evita que calidad la vea y dispare la consulta sin necesidad. */}
      {user?.role === 'ADMINISTRADOR' && (
        <RutaConfigCard
          titulo="Archivo de packings"
          loadingLabel="Consultando la ruta configurada…"
          tipo="archivo"
          inputId="togroup-packing-ruta"
          inputLabel="Ruta nueva (archivo .xlsx, local o UNC)"
          queryKey={['togroup-packing-source']}
          queryFn={api.packingSource}
          mutationFn={api.guardarPackingSource}
        />
      )}
    </>
  )
}
