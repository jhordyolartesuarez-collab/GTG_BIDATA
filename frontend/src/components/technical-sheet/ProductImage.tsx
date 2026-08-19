// Imagen del producto dentro de la ficha -- resuelve por SKU exclusivamente
// vía el backend (nunca file://, nunca una ruta local). Sección 20 del
// encargo: la ausencia de imagen es una ADVERTENCIA, nunca bloquea nada.
import { useQuery } from '@tanstack/react-query'
import * as imagesApi from '../../api/images'

export function ProductImage({ sku, lNegocio }: { sku: string; lNegocio: string }) {
  const trimmedSku = sku.trim()
  const statusQuery = useQuery({
    queryKey: ['product-image-status', trimmedSku, lNegocio],
    queryFn: ({ signal }) => imagesApi.obtenerEstadoImagen(trimmedSku, lNegocio || undefined, signal),
    enabled: trimmedSku !== '',
    staleTime: 60_000,
  })

  if (trimmedSku === '') {
    return <ImagePlaceholder mensaje="Sin SKU: no se puede buscar una imagen." />
  }
  if (statusQuery.isLoading) {
    return <ImagePlaceholder mensaje="Cargando imagen…" />
  }
  const status = statusQuery.data?.status
  if (statusQuery.isError || status === 'NO_ENCONTRADA' || status === 'VACIA' || status === 'ILEGIBLE') {
    return <ImagePlaceholder mensaje={`Imagen no disponible para el SKU ${trimmedSku}`} />
  }

  return (
    <img
      src={imagesApi.urlImagenProducto(trimmedSku, lNegocio || undefined)}
      alt={`Fotografía del producto SKU ${trimmedSku}`}
      onError={(e) => {
        // Defensa adicional si el archivo cambia entre la consulta de estado
        // y la carga real de la imagen (condición de carrera poco probable,
        // pero no debe dejar un ícono de imagen rota dentro de la ficha).
        e.currentTarget.style.display = 'none'
        e.currentTarget.insertAdjacentHTML(
          'afterend',
          `<div class="ts-image-placeholder" role="img" aria-label="Imagen no disponible para el SKU ${trimmedSku}">Imagen no disponible para el SKU ${trimmedSku}</div>`,
        )
      }}
    />
  )
}

function ImagePlaceholder({ mensaje }: { mensaje: string }) {
  return (
    <div className="ts-image-placeholder" role="img" aria-label={mensaje}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
        <rect x="3" y="3" width="18" height="18" rx="1" />
        <circle cx="8.5" cy="8.5" r="1.5" />
        <path d="M21 15l-5-5L5 21" />
      </svg>
      <span>{mensaje}</span>
    </div>
  )
}
