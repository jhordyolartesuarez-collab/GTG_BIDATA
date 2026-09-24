// Ficha técnica de un producto YA GUARDADO, en su propia pestaña (sección 9
// del encargo). No es una segunda implementación de la ficha: monta el mismo
// `TechnicalSheetPreview` que usan Editar/Grilla/Agregar/Híbrido, con los
// datos que devuelve la API para ese Modelo. Ruta protegida por sesión, sin
// datos del producto en la URL.
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import * as productsApi from '../../api/products'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { EmptyState } from '../../components/feedback/StateViews'
import { TechnicalSheetPreview } from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData, productToLogicalRecord } from '../../utils/technicalSheetMapping'
import { parseProductEditSearch } from '../../utils/productRoutes'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'

export function TechnicalSheetPage() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { modelo } = parseProductEditSearch(searchParams)
  useDocumentTitle(modelo ? `Ficha ${modelo}` : 'Ficha técnica')

  const query = useQuery({
    queryKey: ['producto-ficha', modelo],
    queryFn: ({ signal }) => productsApi.buscarPorModelo(modelo!, signal),
    enabled: !!modelo,
  })

  if (!modelo) {
    return (
      <div className="page-shell space-y-3">
        <EmptyState title="Falta indicar el Modelo de la ficha a mostrar." />
        <Link to="/buscar" className="text-sm font-medium text-[var(--color-info)] underline">
          Volver a buscar
        </Link>
      </div>
    )
  }
  if (query.isLoading) return <LoadingBlock label="Cargando ficha técnica…" />
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />

  const producto = query.data?.producto
  if (!producto) {
    return (
      <div className="page-shell space-y-3">
        <EmptyState title={`No se encontró ningún producto con Modelo "${modelo}".`} />
        <Link to="/buscar" className="text-sm font-medium text-[var(--color-info)] underline">
          Volver a buscar
        </Link>
      </div>
    )
  }

  const registro = productToLogicalRecord(producto)
  const actual = buildTechnicalSheetData((logico) => registro[logico])

  return (
    <TechnicalSheetPreview
      productos={[{ id: String(producto.modelo), etiqueta: `${producto.modelo} — ${producto.descripcion ?? ''}`, actual }]}
      vistaInicial="ACTUAL"
      modoInicial="FICHA_LIMPIA"
      // Al abrirse en pestaña propia no hay "atrás" dentro de la aplicación:
      // si el historial tiene entrada previa se vuelve, si no se cierra.
      onClose={() => {
        if (window.history.length > 1) navigate(-1)
        else window.close()
      }}
    />
  )
}
