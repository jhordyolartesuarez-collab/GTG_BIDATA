export const EVENTO_MAHORAGA = 'gtg:mahoraga'
/** Lo deja UpdatePrompt justo antes de recargar con la versión nueva. */
export const MARCA_VERSION_NUEVA = 'gtg-mahoraga-version-nueva'

/** La rueda de Mahoraga (MahoragaWheel) gira una vez: el sistema "se adaptó"
 * (guardado real completado o versión nueva aplicada). `discreta`: para guardados
 * frecuentes (veredicto, medidas) -- chica, en la esquina y rápida, sin tapar nada. */
export function girarMahoraga(opciones?: { discreta?: boolean }) {
  window.dispatchEvent(new CustomEvent(EVENTO_MAHORAGA, { detail: { discreta: Boolean(opciones?.discreta) } }))
}
