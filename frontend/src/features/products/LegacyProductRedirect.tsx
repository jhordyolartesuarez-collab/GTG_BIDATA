import { Navigate, useParams } from 'react-router-dom'
import { buildProductEditUrl } from '../../utils/productRoutes'

// Compatibilidad con la ruta antigua `/productos/:modelo`. Solo se alcanza
// para Modelos sin '/' (uno con '/' nunca produce esta única ruta desde el
// navegador). Redirige de una vez a la ruta segura por query parameter.
export function LegacyProductRedirect() {
  const { modelo } = useParams<{ modelo: string }>()
  return <Navigate to={buildProductEditUrl(modelo ?? '')} replace />
}
