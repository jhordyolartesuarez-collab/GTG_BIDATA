import { execFileSync } from 'node:child_process'
import path from 'node:path'

/** Sentencias de borrado del usuario E2E, en el ORDEN que exigen las claves
 * foráneas de la base auxiliar.
 *
 * `devices` referencia `users(username)` desde la fase de autorización de
 * dispositivos (2026-08-13), y ni el setup ni el teardown se actualizaron
 * entonces: ambos borraban sesiones e intentos y luego el usuario, lo que
 * lanzaba `sqlite3.IntegrityError: FOREIGN KEY constraint failed`. En el
 * teardown el fallo quedaba silenciado por un `catch` vacío, así que el
 * usuario nunca se borraba y cada corrida dejaba un dispositivo más: al
 * revisarlo el 2026-08-25 había 17 acumulados. En el setup el fallo abortaba
 * `globalSetup`, el usuario no llegaba a existir y TODOS los specs morían
 * después en `loginFast` con "no se pudo obtener la sesión compartida" -- un
 * síntoma que no señalaba a su causa en ningún momento.
 */
export function sentenciasDeBorrado(usuario: string): string {
  const u = JSON.stringify(usuario)
  return `
    conn.execute("DELETE FROM device_events WHERE device_id IN (SELECT device_id FROM devices WHERE username=?)", (${u},))
    conn.execute("DELETE FROM devices WHERE username=?", (${u},))
    conn.execute("DELETE FROM device_recovery_codes WHERE username=?", (${u},))
    conn.execute("DELETE FROM sessions WHERE username=?", (${u},))
    conn.execute("DELETE FROM login_attempts WHERE username=?", (${u},))
    conn.execute("DELETE FROM users WHERE username=?", (${u},))`
}

/** Ejecuta un script Python contra el backend del proyecto. */
export function ejecutarEnBackend(cuerpo: string): void {
  const backendDir = path.resolve(import.meta.dirname, '../../backend')
  const python = path.join(backendDir, '.venv', 'Scripts', 'python.exe')
  const script = `
import sys
sys.path.insert(0, ${JSON.stringify(backendDir)})
from app.core.config import get_settings
from app.services import auth_service, device_service, history_db
settings = get_settings()
with history_db.session(settings.META_DB_PATH) as conn:
${cuerpo}
`
  execFileSync(python, ['-c', script], { stdio: 'inherit' })
}

/** Aprueba las solicitudes de dispositivo PENDIENTES del usuario E2E.

 * Desde la fase de autorizacion de dispositivos (2026-08-13) un login desde un
 * dispositivo desconocido responde 403 aunque las credenciales sean correctas:
 * crea una solicitud y la deja PENDIENTE. Es el mismo flujo de dos pasos que
 * el backend ya cubre con `login_con_dispositivo_autorizado` en su conftest.
 *
 * Los specs de la suite comprueban las FUNCIONES de la aplicacion, no la
 * barrera de dispositivo -- esa tiene sus propias pruebas dedicadas
 * (`test_devices_api.py`, `test_device_service.py`). Aqui se aprueba la
 * solicitud recien creada en la base auxiliar LOCAL, para un usuario
 * desechable que el teardown borra: nunca se salta la autenticacion, se
 * completa el segundo paso del flujo real.
 */
export function aprobarDispositivosPendientes(usuario: string): void {
  const u = JSON.stringify(usuario)
  ejecutarEnBackend(`    for fila in device_service.listar(conn):
        if fila["username"] == ${u} and fila["estado"] == device_service.ESTADO_PENDIENTE:
            device_service.aprobar(conn, fila["device_id"], actor=${u}, dias=7)
    print("dispositivos E2E aprobados")`)
}
