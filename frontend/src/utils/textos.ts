// Formatos de texto compartidos (salieron de features/casos al quitar los casos, 2026-12-01).

export function fechaHora(iso: string | null | undefined): string {
  if (!iso) return '-'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('es', { dateStyle: 'short', timeStyle: 'short' })
}

/** "@ml" justo antes del cursor -> la mención que se está escribiendo (chat del almacén). */
export function mencionEnCurso(texto: string, cursor: number): { inicio: number; prefijo: string } | null {
  const m = /(^|\s)@([A-Za-z0-9_.-]{0,40})$/.exec(texto.slice(0, cursor))
  return m ? { inicio: cursor - m[2].length - 1, prefijo: m[2].toLowerCase() } : null
}
