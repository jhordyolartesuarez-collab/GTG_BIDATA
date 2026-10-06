# Usuario EVENTURA (Fase 3, 2026-10-06)

Responsable de Control de Calidad, Servicio Técnico y Postventa. Relacionado:
[[INDEX]], [[AUTHENTICATION]], [[DEVICE_AUTHORIZATION]],
[[CAPTURA_FUENTES_EQUIPO]].

## Qué es

| | |
|---|---|
| Usuario | `EVENTURA` |
| Rol | `CONTROL_CALIDAD`: **los mismos permisos** que MLUIS, QJOSEPH y JSERNA (Fotos de fuentes completo, ficha de producto en lectura). Nada de guardado, exportar, ACTUALIZAR DATA, conciliación, dispositivos, historial ni dashboard. |
| Permiso funcional | `AUTORIDAD_CASOS`: autoridad final DENTRO de Fotos de fuentes (evaluar observaciones, decidir solución en la misma sede o movimiento entre ATE CENTRAL y CANGALLO, aprobar movimientos, visto bueno final del informe, cierre). No abre ninguna pantalla ni endpoint nuevo: lo exigen las acciones de la Fase 4 (casos). No es un rol administrativo. |
| Contraseña | **Temporal**, generada al crear el usuario y obligatoria de cambiar en el primer ingreso. |

## Por qué la contraseña no es `123456`

El encargo pidió `123456`, pero la política vigente del sistema exige **8
caracteres como mínimo** (`ChangePasswordRequest.new_password` en el backend
y `MIN_LARGO` en la pantalla de cambio). El encargo indica que, en ese caso,
se use una contraseña temporal segura y se documente:

- se genera al crear el usuario con `secrets` (12 caracteres en 3 grupos,
  p. ej. `Kq7m-Tz4p-Wx9a`, sin letras que se confunden como 0/O o 1/l/I);
- se muestra **una sola vez** en la consola de quien lo crea; nunca queda en
  un archivo, un log ni el repositorio;
- se guarda como hash scrypt con sal, igual que todas;
- mientras no se cambie, el **backend** responde 403
  `CAMBIO_DE_CONTRASENA_REQUERIDO` a todo salvo `/api/auth/me`,
  `/api/auth/change-password` y `/api/auth/logout`, y la interfaz solo muestra
  la pantalla "Cambiar contraseña", sin menú. Ocultar botones no es la única
  barrera.

## Cómo crearlo (en la PC servidora)

1. Actualizar el código y reiniciar el backend (ver la guía general).
2. Doble clic en **`CREAR_USUARIO_EVENTURA.cmd`** (raíz del proyecto). Ejecuta
   `backend\scripts\crear_usuario.py EVENTURA --rol CONTROL_CALIDAD --temporal --permiso AUTORIDAD_CASOS`
   contra la base auxiliar del `.env`. Anotar la contraseña temporal que
   muestra y entregarla en persona.
   - Si EVENTURA ya existe, no crea otro ni cambia nada (sin distinguir
     mayúsculas).
   - Usuario y permiso se crean juntos: o queda todo, o nada.
3. EVENTURA entra desde su celular o PC con esa contraseña: el sistema avisa
   "Dispositivo pendiente de autorización".
4. JOLARTE aprueba ese dispositivo desde su celular principal
   (Administración > Dispositivos).
5. EVENTURA vuelve a tocar "Ingresar": entra directo a "Cambiar contraseña",
   escribe la temporal como "actual", elige la suya (8 caracteres o más,
   distinta de la temporal) y queda en Fotos de fuentes.

## Mantenimiento

- Ver o cambiar permisos funcionales:
  `backend\.venv\Scripts\python.exe backend\scripts\permisos_usuario.py EVENTURA [--otorgar|--revocar AUTORIDAD_CASOS]`.
- Olvidó la contraseña: `CREAR_ADMINISTRADOR.cmd reset-password --username EVENTURA`
  (funciona con cualquier usuario; la nueva se escribe oculta). OJO: deja una
  contraseña DEFINITIVA que conoce quien la escribió (no obliga a cambiarla);
  pedirle a EVENTURA que la cambie desde Cuenta > Cambiar contraseña.
- Desactivar: `CREAR_ADMINISTRADOR.cmd deactivate --username EVENTURA`.

## Implementación

- `users.debe_cambiar_password` (columna nueva, 0 por defecto: ningún usuario
  existente queda obligado) y tabla `permisos_funcionales` (usuario, permiso,
  quién y cuándo). Ambas se crean solas en el primer arranque (cambio de
  huella del esquema, ver [[RENDIMIENTO_FASE2]]).
- `permisos_service.py`: catálogo cerrado `PERMISOS`; otorgar es idempotente.
- `deps.require_sesion` (sesión + dispositivo, aunque la contraseña sea
  temporal) y `deps.require_authenticated_user` (lo anterior + contraseña ya
  cambiada), base de `require_admin` y `require_calidad_o_admin`.
  `deps.require_permiso("AUTORIDAD_CASOS")` se suma a la dependencia de rol de
  una ruta (Fase 4).
- `/api/auth/me` y el login devuelven `debe_cambiar_password` y `permisos`.
  Cambiar la contraseña quita la marca, rechaza repetir la misma y cierra las
  DEMÁS sesiones abiertas de ese usuario (la que hizo el cambio sigue).
- `deps.debe_cambiar_password` falla CERRADO: una fila real de sesión sin la
  columna da error en vez de dejar pasar (solo los dobles de prueba, que son
  `dict`, se toleran sin la clave).
- Frontend: `ProtectedRoute` lleva a `/cuenta/contrasena` sin menú;
  `ChangePasswordPage` muestra el aviso, "Cerrar sesión", y al terminar
  refresca la sesión y entra a la pantalla del rol.

## Revisión (subagente `revisor`)

Sin violaciones de la sección 1 de CLAUDE.md. Confirmó que con la contraseña
temporal solo responden `/me`, `/change-password` y `/logout` (más lo que ya
era público), que nada queda en texto plano, que EVENTURA no recibe permisos
administrativos y que ningún usuario existente queda obligado a cambiar.
Endurecimientos aplicados: falla cerrado si falta la columna, y cambiar la
contraseña cierra las otras sesiones. Quedan anotados (no aplicados): el
`reset-password` de arriba no obliga a cambiarla, y la contraseña temporal no
caduca sola (la acota la aprobación del dispositivo por JOLARTE).

## Pruebas

- `backend/tests/test_usuario_eventura.py` (35): creación con hash, nunca
  texto plano, sin duplicar (3 variantes de mayúsculas), atómica; primer
  ingreso real con dispositivo pendiente -> aprobado -> cambio obligatorio ->
  temporal inválida -> nueva válida; matriz de permisos = la de
  CONTROL_CALIDAD (`RUTAS_PROHIBIDAS`/`RUTAS_PERMITIDAS` de
  `test_control_calidad_authorization.py`); `AUTORIDAD_CASOS` solo para
  EVENTURA (MLUIS, JSERNA y JOLARTE -> 403); base anterior migrada sin
  obligar a nadie; cambiar la contraseña cierra las otras sesiones; falla
  cerrado sin la columna; los dos scripts ejecutados de verdad.
- `frontend/src/features/auth/ContrasenaTemporal.test.tsx` (5).
- Navegador real (Chromium, backend real con datos sintéticos, 1280x800 y
  390x844): 16 de 16 comprobaciones del recorrido completo, sin errores de
  JavaScript.
