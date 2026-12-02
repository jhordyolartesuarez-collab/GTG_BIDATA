export function hastaCuando(hasta: string): string {
  if (hasta === 'SIEMPRE') return 'Siempre'
  return `Hasta ${new Date(hasta).toLocaleString('es', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}`
}
