// Mensajes de error de los casos. El servidor ya explica con sus palabras
// por qué no se puede (permiso funcional, estado, dato faltante): eso se
// muestra tal cual en vez del "No tienes permiso" genérico. Nunca trae rutas
// ni texto de excepciones (lo garantiza el backend).
import { ApiClientError } from '../../api/client'
import { describeApiError } from '../../components/feedback/StateViews'

export const esCambioEntreTanto = (err: unknown) =>
  err instanceof ApiClientError && err.status === 409 && err.codigo === 'CASO_CAMBIO_ENTRE_TANTO'

export function mensajeErrorCaso(err: unknown): string {
  if (esCambioEntreTanto(err)) {
    return 'Otra persona cambió el caso mientras lo veías. Ya se muestra lo último: revísalo y vuelve a confirmar.'
  }
  if (err instanceof ApiClientError && (err.status === 400 || (err.status === 403 && err.codigo === 'ACCESO_DENEGADO')) && err.message) {
    return err.message
  }
  return describeApiError(err)
}
