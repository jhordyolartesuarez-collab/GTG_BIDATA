import type { ExtrasMensaje } from '../../api/misAvisos'

// Los límites son los del servidor (`chat_adjuntos_service.py`): aquí solo se avisan antes de subir.
export const MAX_MB = 10
export const MAX_ADJUNTOS = 10
export const TIPOS_FOTO = ['image/jpeg', 'image/png', 'image/webp']
export const EXTENSIONES = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'xlsm', 'ppt', 'pptx', 'txt', 'csv', 'zip', 'jpg', 'jpeg',
  'png', 'webp', 'heic', 'mp4']

/** `crypto.randomUUID` no existe por HTTP en la red de la oficina. */
export const nuevoId = (): string =>
  crypto.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`

export function pesoTexto(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/** Un mensaje en pocas palabras, para citarlo. */
export function enCorto({ texto, tarjeta, adjuntos = [] }: ExtrasMensaje & { texto: string }): string {
  if (texto) return texto
  if (tarjeta) return tarjeta.titulo
  return adjuntos.every((a) => a.foto) ? '📷 Foto' : '📄 Archivo'
}

export const extension = (nombre: string) => nombre.split('.').pop()!.toUpperCase()

/** Dónde se abre lo que tapa la pantalla (cámara, visor): el packing a pantalla completa no deja ver nada fuera de su marco. */
export const sobreTodo = () => document.querySelector('.visor-marco') ?? document.body
