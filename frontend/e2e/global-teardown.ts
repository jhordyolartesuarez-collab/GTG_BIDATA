import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { E2E_USERNAME } from './test-credentials'

/** Borra el administrador desechable de la suite E2E y sus sesiones/intentos
 * de la base auxiliar local -- nunca deja credenciales de prueba residentes. */
export default function globalTeardown() {
  const backendDir = path.resolve(import.meta.dirname, '../../backend')
  const python = path.join(backendDir, '.venv', 'Scripts', 'python.exe')
  const script = `
import sys
sys.path.insert(0, ${JSON.stringify(backendDir)})
from app.core.config import get_settings
from app.services import history_db
settings = get_settings()
with history_db.session(settings.META_DB_PATH) as conn:
    conn.execute("DELETE FROM sessions WHERE username=?", (${JSON.stringify(E2E_USERNAME)},))
    conn.execute("DELETE FROM login_attempts WHERE username=?", (${JSON.stringify(E2E_USERNAME)},))
    conn.execute("DELETE FROM users WHERE username=?", (${JSON.stringify(E2E_USERNAME)},))
print("e2e admin removed")
`
  try {
    execFileSync(python, ['-c', script], { stdio: 'inherit' })
  } catch {
    // no bloquear la corrida por un teardown fallido (p.ej. backend ya detenido)
  }
}
