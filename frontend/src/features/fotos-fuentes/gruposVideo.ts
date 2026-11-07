// Videos de Producto (`VIDEO/`) y de Evidencia de la observación (`OBS/videos/`), 2026-11-07.
// Fuera de `api/fotosFuentes.ts` a propósito: son cálculos puros y las pruebas reemplazan ese módulo entero.
import type { EstadoCaptura, GrupoVideo, TipoFuente } from '../../api/fotosFuentes'

/** El grupo de video que corresponde a un tipo de foto: solo Evidencia tiene los suyos aparte. */
export const grupoDeVideo = (tipo: TipoFuente): GrupoVideo => (tipo === 'OBS' ? 'OBS' : 'VIDEO')

/** La parte del estado con los videos de ese grupo. */
export const videosDe = (estado: EstadoCaptura, grupo: GrupoVideo) => (grupo === 'OBS' ? estado.VIDEO_OBS : estado.VIDEO)
