import { E2E_USERNAME, E2E_PASSWORD } from './test-credentials'
import { ejecutarEnBackend, sentenciasDeBorrado } from './limpiar-usuario-e2e'

/** Crea el administrador desechable de la suite E2E llamando directamente a
 * `auth_service` vía Python (no existe endpoint de registro, por diseño) --
 * siempre contra la base auxiliar local, nunca contra los Excel.
 *
 * El borrado previo es incondicional (sobre un usuario que no existe no borra
 * nada) y respeta el orden de las claves foráneas; ver `limpiar-usuario-e2e.ts`
 * para por qué eso importa. */
export default function globalSetup() {
  ejecutarEnBackend(`${sentenciasDeBorrado(E2E_USERNAME)}
    auth_service.create_user(conn, username=${JSON.stringify(E2E_USERNAME)}, password=${JSON.stringify(E2E_PASSWORD)}, role="ADMINISTRADOR")
    print("e2e admin ready")`)
}
