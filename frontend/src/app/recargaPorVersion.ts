// Fusionar en master publica el frontend en Netlify al instante (netlify.toml). Una pestaña abierta desde antes
// pide pantallas de la versión anterior, que ya no existen: Netlify responde el index.html y el navegador falla con
// «Failed to fetch dynamically imported module». Vite avisa con `vite:preloadError`: se recarga sola para traer la
// versión nueva. Como mucho una vez por minuto: si el archivo falta de verdad, se ve el error, sin recargar en bucle.
const CLAVE = 'gtg_recarga_por_version'

export function instalarRecargaPorVersion(recargar = () => window.location.reload()): void {
  window.addEventListener('vite:preloadError', (e) => {
    try {
      if (Date.now() - Number(sessionStorage.getItem(CLAVE) ?? 0) < 60_000) return
      sessionStorage.setItem(CLAVE, String(Date.now()))
    } catch {
      return // sin almacenamiento no hay cómo evitar el bucle: queda el error
    }
    e.preventDefault()
    recargar()
  })
}
