// «Ver como» (2026-12-19): el administrador mira el sistema con los permisos reales de otro rol, sin guardar nada.
// La cookie solo baja permisos y la aplica el servidor (`deps._ver_como`): /me ya responde con ese rol, así que el
// menú y las pantallas no necesitan saber nada más. Dura hasta salir, cerrar sesión o cerrar el navegador.
import * as authApi from '../../api/auth'

const COOKIE = 'gtg_ver_como'
const poner = (valor: string, resto = '') => { document.cookie = `${COOKIE}=${valor}; path=/; SameSite=Lax${resto}` }

export const quitarVerComo = () => poner('', '; max-age=0')
export const hayVerComo = () => document.cookie.split('; ').some((c) => c.startsWith(`${COOKIE}=`))

/** Recarga entera a propósito: nada de lo que ya cargó el administrador queda a la vista del otro rol. */
export async function verComo(rol: string): Promise<void> {
  poner(rol)
  let aplicado = false
  try {
    aplicado = (await authApi.me()).viendo_como === rol
  } finally {
    if (!aplicado) quitarVerComo()
  }
  if (!aplicado) throw new Error('Falta reiniciar el servidor con la versión nueva.')
  location.assign('/')
}

export function salirDeVerComo(): void {
  quitarVerComo()
  location.assign('/usuarios')
}
