import { isStandaloneNow } from '../components/pwa/useInstallPrompt'

// La app instalada siempre abre en '/'. Si el celular la cerró (memoria, o deslizarla), vuelve a la última pantalla.
// Solo instalada: en el navegador, escribir la dirección sigue llevando al inicio. La dirección ya dice qué packing
// o modelo era; permisos y sesión los revisa `ProtectedRoute` como siempre.
const CLAVE = 'gtg_ultima_ruta'
// Sin menú para salir: el login y la plantilla en ventana propia.
const SIN_MENU = ['/login', '/fotos-fuentes/plantilla']

export function guardarRuta({ pathname, search }: { pathname: string; search: string }): void {
  if (!isStandaloneNow() || SIN_MENU.includes(pathname)) return
  try {
    localStorage.setItem(CLAVE, pathname + search)
  } catch {
    // sin almacenamiento: abre en el inicio, como antes
  }
}

/** Antes de crear el router. Un enlace directo (un aviso, por ejemplo) manda sobre lo recordado. */
export function volverALaUltimaRuta(): void {
  if (!isStandaloneNow() || location.pathname + location.search !== '/') return
  try {
    const ruta = localStorage.getItem(CLAVE)
    if (ruta?.startsWith('/') && !ruta.startsWith('//')) history.replaceState(null, '', ruta)
  } catch {
    // ídem
  }
}

/** Al cerrar sesión (el que entre después empieza en su inicio) y si una pantalla falla (la app no tiene barra de
 * direcciones: sin esto se abriría siempre en la pantalla rota). */
export function olvidarRuta(): void {
  try {
    localStorage.removeItem(CLAVE)
  } catch {
    // ídem
  }
}
