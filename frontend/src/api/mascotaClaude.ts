// Modo Claude de la mascota (fase 3A, docs/MASCOTA.md). Claude lee y PROPONE;
// guardar sigue siendo el editor de siempre con su vista previa.
import { apiRequest } from './client'

export interface EstadoClaude {
  disponible: boolean
  /** Por qué no está disponible (apagado, falta la clave o el SDK), en palabras para el usuario. */
  motivo: string | null
}

export interface CambioPropuesto {
  campo: string
  etiqueta: string
  antes: string
  despues: string
}

export interface PropuestaClaude {
  id: string
  modelo: string
  motivo: string
  cambios: CambioPropuesto[]
}

export interface RespuestaTurno {
  conversacion: string
  respuesta: string
  propuestas: PropuestaClaude[]
}

/** Código con el que el servidor pide volver a escribir la contraseña. */
export const CODIGO_SESION = 'MASCOTA_CLAUDE_SESION'

export function estado(signal?: AbortSignal) {
  return apiRequest<EstadoClaude>('/api/mascota/claude/estado', { signal })
}

export function abrirSesion(password: string) {
  return apiRequest<{ sesion: string; expira_en_segundos: number }>('/api/mascota/claude/sesion', {
    method: 'POST',
    body: { password },
  })
}

/** Un turno puede tardar más que los 26 s del proxy de Netlify: va en segundo plano y,
 * mientras espera, `alAvanzar` recibe el paso en curso ("Buscando TWLC1256…"). */
export function turno(
  datos: { sesion: string; conversacion: string | null; mensaje: string },
  alAvanzar: (paso: string) => void,
  signal?: AbortSignal,
) {
  return apiRequest<RespuestaTurno>('/api/mascota/claude/turno', {
    method: 'POST',
    body: datos,
    signal,
    enSegundoPlano: true,
    alAvanzar: (d) => {
      const paso = (d as { avance?: unknown } | null)?.avance
      if (typeof paso === 'string' && paso) alAvanzar(paso)
    },
  })
}
