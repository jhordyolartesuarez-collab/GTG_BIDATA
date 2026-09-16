import { useMediaQuery } from '../../hooks/useMediaQuery'

/** Debajo de esta altura, en horizontal, no queda espacio para apilar
 * toolbar + documento + avisos en 3 franjas -- ver TechnicalSheetPreview.tsx.
 * Cubre tanto un celular en landscape (~350-450px de alto) como una ventana
 * de escritorio poco alta; DELIBERADAMENTE sin tope de ancho, porque un
 * celular en landscape mide 650-900px de ancho lógico -- más que cualquier
 * corte de ancho por "celular" (ver el bug de e7ff935: `usePantallaAngosta`
 * con corte de ancho nunca detecta el landscape real). */
const MAX_HEIGHT_PX = 500

/** Ventana ancha y baja (celular en landscape, o una ventana de escritorio
 * poco alta) -- dispara el layout de dos columnas de la vista previa. */
export function useVentanaApaisadaBaja(): boolean {
  return useMediaQuery(`(max-height: ${MAX_HEIGHT_PX}px) and (orientation: landscape)`)
}
