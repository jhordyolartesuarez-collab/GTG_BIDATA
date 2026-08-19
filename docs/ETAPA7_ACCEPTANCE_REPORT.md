# ETAPA7_ACCEPTANCE_REPORT.md — Reporte de aceptación de la Etapa 7 (2026-08-05)

Creación segura del administrador real, validación local de la interfaz y preparación operativa. Ver `CLAUDE.md` (sección "Operación local y administrador") y `ESTADO_PROYECTO.md` (sección "ETAPA 7") para el contexto permanente; este documento es la evidencia detallada de la corrida de aceptación.

## 1. Alcance

No se repitieron las auditorías de Etapas 1-6. No se reconstruyó el backend ni el frontend. No se habilitó escritura real en ningún momento. No se modificó ningún Excel original. No se accedió a producción. No se eliminó ninguna hoja auxiliar del XLSM. No se ejecutó ninguna macro ni automatización COM. No se usó `openpyxl.save()`.

## 2. Hashes iniciales (antes de tocar cualquier código)

| Archivo | Hash SHA-256 | Tamaño | Fecha |
|---|---|---|---|
| Información de datos técnicos.xlsm | `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10` | 6,750,582 bytes | 2026-08-04 09:05:28 |
| ZK_ORDENAMIENTO.xlsx | `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36` | 2,151,119 bytes | 2026-07-31 09:00:56 |

Coinciden exactamente con los esperados. Ningún archivo bloqueado por otro proceso. No se restauró nada porque no hubo diferencia.

## 3. CLI de administrador (`scripts/create_admin.py`)

Reescrito con subcomandos `create` / `reset-password` / `deactivate` / `activate` / `status`, todos sobre `auth_service` (sin lógica nueva de autenticación, reutiliza `create_user`/`set_password`/`set_active`/`get_user` de la Etapa 6). La contraseña se pide siempre con `getpass` (oculta, dos veces en `create`/`reset-password`), nunca por argumento, nunca impresa, nunca registrada. `status` imprime usuario/rol/activo/creado/último acceso y **nunca** `password_hash`/`password_salt` (verificado por prueba automatizada que compara el hash real contra la salida capturada).

**No se creó ningún administrador real.** Se verificó que la tabla `users` de `data/bd_mejorada_meta.sqlite3` estaba vacía (0 filas) al inicio de la etapa — no existe todavía un administrador real de BD_MEJORADA.

### Comando exacto para que el usuario cree su administrador real (pendiente de ejecución manual)

```
cd "C:\Users\Intel\Documents\BD_MEJORADA"
backend\.venv\Scripts\python.exe scripts\create_admin.py create --username admin
```

El asistente **no ejecutó este comando** ni ingresó ninguna contraseña real en ningún momento de esta sesión — ver sección 8 de `docs/ADMIN_MANAGEMENT.md`.

## 4. Administrador de fixture para las pruebas (`qa_etapa7`)

Creado directamente vía `auth_service.create_user` (no vía CLI interactivo, para poder automatizar) con una contraseña aleatoria de 24 caracteres (`secrets.token_urlsafe(18)`), guardada temporalmente en `temp/qa_etapa7_credentials.txt` (dentro de `.gitignore`, nunca mostrada al usuario, nunca en este reporte). Mismo patrón que `qa_smoketest` de la Etapa 6. **Eliminado al cierre de esta etapa** (sección 15).

## 5. Sesión y autenticación — validado por HTTP real y por navegador real

| Caso | Resultado |
|---|---|
| Login incorrecto | `401 CREDENCIALES_INVALIDAS` |
| Login correcto | `200`, cookie `bd_mejorada_session` (HttpOnly) |
| `GET /api/auth/me` con cookie | `200`, usuario/rol correctos |
| Ruta protegida sin cookie | `401 NO_AUTENTICADO` |
| Ruta protegida con cookie | `200` |
| 5 intentos fallidos consecutivos | 6º intento: `401 CUENTA_BLOQUEADA`, "900 segundos" (`MAX_LOGIN_ATTEMPTS=5`, `LOGIN_LOCKOUT_MINUTES=15`, coincide con `.env`) |
| Logout | `200 {"cerrado": true}`, cookie borrada |
| Ruta protegida tras logout | `401 NO_AUTENTICADO` |
| `POST /api/save/commit` sin sesión | `401 NO_AUTENTICADO` (la protección de ruta actúa antes que la lógica del endpoint) |
| `POST /api/save/commit` con sesión válida | `503 WRITE_DISABLED` |

Verificado también desde el navegador real (Playwright): login con `qa_etapa7`, encabezado muestra el usuario, aviso "MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO" visible en escritorio y en móvil, logout redirige a `/login`.

## 6. Flujos funcionales — validado por HTTP real y por navegador real

- **Dashboard**: `GET /api/dashboard/summary` → 7,571 productos, cifras idénticas a las auditadas en Etapas 1-2 (7,538 completos, 33 incompletos, 99.56%, 7,368 VIGENTE, 203 DESCONTINUADO). Verificado también visualmente (captura `02_dashboard_escritorio.png`).
- **Búsqueda individual**: Modelo real (`241208`) encontrado con ficha completa; Modelo inexistente (`ZZZ-NO-EXISTE-9999`) responde `encontrado:false` sin error.
- **Búsqueda masiva**: 3 entradas (`241208`, `241208`, `ZZZ-NO-EXISTE-9999`) → 1 encontrado, 1 duplicado, 1 no encontrado — clasificación correcta.
- **Edición + auditoría previa**: fila completa del producto 241208 con un único campo modificado (`observaciones`, marcado `PRUEBA-ETAPA7`) → auditoría previa con 1 cambio, 0 errores, `puede_guardarse: true`. Repetido desde la interfaz real (captura `07_editor_auditoria_previa.png`).
- **Alta bloqueada por ZK**: Modelo ficticio (`ZZZ-PRUEBA-FICTICIA-ETAPA7-9999`) sin registro en `ZK_ORDENAMIENTO.xlsx` → bloqueado con "No se pudo determinar VIGENTE... (estado: NO_ENCONTRADO)", confirma la regla de negocio de la Etapa 3.
- **Dry-run**: ejecutado tanto por HTTP directo como desde la interfaz real. Transiciones `PREVIEW_CREATED → PREVIEW_VALID → WAITING_FOR_LOCK → LOCK_ACQUIRED → BACKUP_CREATED → TEMP_CREATED → XML_WRITTEN → TEMP_VERIFIED → REPLACE_DISABLED`. Resultado: `original_modified: false`, `replacement_performed: false`, `temporary_verified: true`, `backup_created: true`. Interfaz muestra "PRUEBA COMPLETADA" (captura `08_dryrun_prueba_completada.png`).
- **Historial**: la operación de dry-run aparece asociada a `usuario: "qa_etapa7"`, `estado: "REPLACE_DISABLED"`, con su detalle de transiciones y el cambio de `observaciones` (capturas `03_historial_escritorio.png`, `04_historial_detalle_dryrun_qa_etapa7.png`).
- **Híbrido/Agregar**: cubiertos por la suite Vitest existente (`AuditPreviewPanel`) y por la suite Playwright (`add-hybrid.spec.ts`) — ver sección 9.

Confirmado tras todo el flujo: hash de `Información de datos técnicos.xlsm` y `ZK_ORDENAMIENTO.xlsx` **idénticos** a los de la sección 2.

## 7. Scripts operativos

`scripts/_common.ps1` (helpers: `Get-ProjectRoot`, `Read-EnvValue`, `Get-ProcessOnPort`, `Get-TrackedProcess`, `Get-DescendantProcessIds`, `Stop-TrackedProcessTree`), `scripts/start_development.ps1`, `scripts/stop_development.ps1`, `scripts/check_status.ps1`, `scripts/run_acceptance.ps1`.

**Defecto real encontrado y corregido durante esta etapa**: al probar `start_development.ps1` en el entorno de esta sesión, `Start-Process` fue rechazado por una restricción de sandbox de la herramienta de automatización (no del script en sí) — el script, tal como estaba escrito, ignoraba ese fallo y reportaba "Backend iniciado (PID )" con un PID vacío, y `Set-Content` escribía un archivo `logs\backend.pid` vacío. Corregido: ambos bloques (`backend`/`frontend`) ahora envuelven `Start-Process` en `try/catch` con `-ErrorAction Stop`, verifican que `$proc`/`$proc.Id` sean válidos, e informan el error y salen con código 1 en vez de reportar un falso éxito. Sin esta corrección, un usuario real en un entorno con la misma restricción habría visto un mensaje de éxito engañoso.

`check_status.ps1` fue validado contra procesos reales (backend/frontend levantados manualmente para esta sesión por la misma razón de sandbox): detectó correctamente PID, puerto, coincidencia PID↔puerto, configuración de `.env`, health HTTP real, y las últimas N líneas de log — ver salida completa en la sección "PROCESO DE CREACIÓN DEL ADMINISTRADOR" del reporte de chat.

`run_acceptance.ps1` no se ejecutó como script único en esta sesión (se ejecutaron sus mismos pasos por separado: pytest, vitest, lint, typecheck, build, Playwright) por la misma restricción de sandbox sobre `Start-Process`/procesos hijos de PowerShell — su lógica interna (llamadas directas a `python.exe`/`npm`, no `Start-Process`) no debería verse afectada en un entorno normal, pero queda pendiente una verificación directa del script completo fuera de este sandbox (ver sección "RIESGOS RESTANTES").

## 8. Pruebas backend

**422 pruebas, 422 pasan, 0 fallos** (409 de Etapas 2-6 + 13 nuevas de Etapa 7). Comando: `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` → `422 passed, 20 warnings in 344.67s`. Los 20 warnings son las mismas deprecaciones informativas ya documentadas en etapas anteriores (`starlette`/`pyparsing` vía `oletools`), sin efecto funcional.

Nuevas: `test_manage_admin_cli.py` (10), `test_write_guard.py` (3).

## 9. Pruebas frontend

**Vitest: 37 pruebas, 37 pasan** (35 de Etapa 6 + 2 nuevas: banner de modo de prueba siempre visible, dry-run asociado al usuario autenticado). **Lint**: 0 errores (6 warnings preexistentes de `react-refresh/only-export-components`, no relacionados con esta etapa). **Typecheck**: limpio. **Build**: exitoso (`dist/`, 484 KB JS / 143 KB gzip).

## 10. Playwright — resultado real, sin inflar

Ver la sección "PLAYWRIGHT" del reporte de chat para el detalle completo caso por caso y la comparación con la Etapa 6.

## 11. Capturas generadas

11 capturas nuevas en `reports/frontend/etapa7/` (login, dashboard escritorio, historial, detalle de operación, estado técnico, buscar, editor con auditoría previa, dry-run completado, dashboard móvil, drawer móvil, editor móvil) — ninguna expone contraseña, cookie, hash completo ni `SESSION_SECRET`. Las 16 capturas de la Etapa 6 en `reports/frontend/` se conservan sin tocar.

## 12. Limpieza al cierre

- `qa_etapa7` eliminado de `users` (junto con sus filas en `sessions`/`login_attempts`).
- `temp/qa_etapa7_credentials.txt` y demás archivos temporales de esta sesión (`temp/qa_*`) eliminados.
- El administrador real **no existe todavía** — queda pendiente de que el usuario ejecute el comando de la sección 3.
- Backend/frontend detenidos al cierre de la sesión de verificación.

## 13. Clasificación final

Ver sección "CLASIFICACIÓN FINAL" del reporte de chat.
