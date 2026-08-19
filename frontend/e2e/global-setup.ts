import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { E2E_USERNAME, E2E_PASSWORD } from './test-credentials'

/** Crea el administrador desechable de la suite E2E llamando directamente a
 * `auth_service` vía Python (no existe endpoint de registro, por diseño) --
 * siempre contra la base auxiliar local, nunca contra los Excel. */
export default function globalSetup() {
  const backendDir = path.resolve(import.meta.dirname, '../../backend')
  const python = path.join(backendDir, '.venv', 'Scripts', 'python.exe')
  const script = `
import sys
sys.path.insert(0, ${JSON.stringify(backendDir)})
from app.core.config import get_settings
from app.services import auth_service, history_db
settings = get_settings()
with history_db.session(settings.META_DB_PATH) as conn:
    if auth_service.get_user(conn, ${JSON.stringify(E2E_USERNAME)}) is not None:
        conn.execute("DELETE FROM sessions WHERE username=?", (${JSON.stringify(E2E_USERNAME)},))
        conn.execute("DELETE FROM login_attempts WHERE username=?", (${JSON.stringify(E2E_USERNAME)},))
        conn.execute("DELETE FROM users WHERE username=?", (${JSON.stringify(E2E_USERNAME)},))
    auth_service.create_user(conn, username=${JSON.stringify(E2E_USERNAME)}, password=${JSON.stringify(E2E_PASSWORD)}, role="ADMINISTRADOR")
print("e2e admin ready")
`
  execFileSync(python, ['-c', script], { stdio: 'inherit' })
}
