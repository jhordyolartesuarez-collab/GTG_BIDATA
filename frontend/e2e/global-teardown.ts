import { E2E_USERNAME } from './test-credentials'
import { ejecutarEnBackend, sentenciasDeBorrado } from './limpiar-usuario-e2e'

/** Borra el administrador desechable de la suite E2E y todo lo que cuelga de
 * él en la base auxiliar local -- nunca deja credenciales de prueba
 * residentes. */
export default function globalTeardown() {
  try {
    ejecutarEnBackend(`${sentenciasDeBorrado(E2E_USERNAME)}
    print("e2e admin removed")`)
  } catch (error) {
    // No se bloquea la corrida por un teardown fallido (p.ej. backend ya
    // detenido), pero TAMPOCO se silencia: un `catch` vacío mantuvo oculto
    // durante semanas que este borrado fallaba siempre por una clave foránea,
    // dejando un dispositivo huérfano por corrida.
    console.error('[global-teardown] no se pudo borrar el usuario E2E:', error)
  }
}
