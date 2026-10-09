// Peso de los informes: texto y límite de adjunto (2026-10-09).
/** Lo máximo que deja adjuntar Thunderbird, según el equipo. */
export const LIMITE_CORREO_BYTES = 121 * 1024 * 1024

export function formatearPeso(bytes: number): string {
  const mb = bytes / (1024 * 1024)
  if (mb >= 1) return `${mb >= 100 ? Math.round(mb) : mb.toFixed(1).replace('.', ',')} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}
