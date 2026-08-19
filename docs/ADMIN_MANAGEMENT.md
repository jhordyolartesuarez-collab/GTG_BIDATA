# ADMIN_MANAGEMENT.md — Gestión del administrador (Etapa 7, 2026-08-05)

Guía operativa del CLI `scripts/create_admin.py`. Complementa `docs/AUTHENTICATION.md` (diseño de autenticación); este documento es la referencia práctica de "cómo hacer X" con el administrador.

Un solo rol existe hoy (`ADMINISTRADOR`). El CLI gestiona usuarios de esa tabla `users` en `data/bd_mejorada_meta.sqlite3` — nunca toca los Excel.

## 1. Requisito previo

Entorno virtual del backend creado e instalado (`backend/.venv`, ver `backend/README.md`). Todos los comandos se ejecutan desde la raíz del proyecto:

```
cd "C:\Users\Intel\Documents\BD_MEJORADA"
```

## 2. Crear el administrador

```
backend\.venv\Scripts\python.exe scripts\create_admin.py create --username admin
```

Pide la contraseña nueva de forma **oculta** (no aparece en pantalla) y una segunda vez para confirmarla. Requisitos mínimos: 8 caracteres. Si el usuario ya existe, el comando se detiene sin modificar nada — usa `reset-password` para cambiarle la contraseña. `--username` es opcional; por defecto usa `ADMIN_USERNAME` del `.env` (`admin`).

**La contraseña nunca se pasa por argumento, nunca se muestra en pantalla, nunca se guarda en ningún log, historial ni archivo del repositorio.** Solo se almacena su hash (`hashlib.scrypt` + sal aleatoria por usuario, ver `docs/AUTHENTICATION.md` sección 2).

## 3. Consultar el estado

```
backend\.venv\Scripts\python.exe scripts\create_admin.py status --username admin
```

Muestra: usuario, rol, activo (SÍ/NO), fecha de creación, fecha del último acceso. **Nunca muestra el hash ni la sal de la contraseña.** Si el usuario no existe, lo indica y sugiere el comando `create`.

## 4. Cambiar la contraseña

```
backend\.venv\Scripts\python.exe scripts\create_admin.py reset-password --username admin
```

Igual que `create` (oculta, dos veces, mínimo 8 caracteres), pero requiere que el usuario **ya exista** — si no existe, se detiene y sugiere `create`. Todas las sesiones activas de ese usuario siguen siendo válidas hasta que expiren o el usuario cierre sesión (el cambio de contraseña no invalida sesiones existentes en esta etapa — ver `docs/AUTHENTICATION.md` sección 9 para lo que no está implementado).

## 5. Desactivar / activar

```
backend\.venv\Scripts\python.exe scripts\create_admin.py deactivate --username admin
backend\.venv\Scripts\python.exe scripts\create_admin.py activate --username admin
```

Un usuario desactivado no puede iniciar sesión (`auth_service.login` lo rechaza incluso con la contraseña correcta) y cualquier sesión existente suya deja de resolverse (`get_session_user` filtra por `active`). Útil para revocar acceso sin borrar el historial de auditoría asociado a ese username.

## 6. Seguridad — qué nunca compartir

- La contraseña del administrador (obviamente) — nadie más que quien la creó debería conocerla.
- El contenido de `data/bd_mejorada_meta.sqlite3` (contiene los hashes de contraseña, aunque no las contraseñas en sí — no debe salir del entorno de producción sin necesidad).
- `SESSION_SECRET` del `.env` — es el pepper de las sesiones; si se filtra junto con la base de datos, un atacante podría intentar validar tokens robados (aunque seguiría necesitando el token de alta entropía en sí).
- Capturas de pantalla del terminal mientras se escribe la contraseña (aunque `getpass` no la muestra, evita grabar la pantalla durante este paso por hábito).

## 7. Recuperación si se pierde acceso

Si nadie recuerda la contraseña del administrador pero se tiene acceso al servidor/máquina donde corre el backend:

```
backend\.venv\Scripts\python.exe scripts\create_admin.py reset-password --username admin
```

Esto no requiere conocer la contraseña anterior — solo acceso al sistema de archivos donde vive `data/bd_mejorada_meta.sqlite3` y el entorno virtual del backend. Es la misma superficie de confianza que cualquier aplicación de un solo administrador local: quien puede ejecutar comandos en el servidor puede resetear la contraseña. No hay recuperación por correo (sin infraestructura de correo en esta etapa, decisión documentada en `docs/AUTHENTICATION.md` sección 9).

Si además se perdió el acceso al archivo `data/bd_mejorada_meta.sqlite3` (borrado o corrupto): el historial de auditoría (`operations`, `product_changes`, etc.) se pierde, pero **BD_PRODUCTOS en el Excel no se ve afectado** — es una base auxiliar, no la fuente maestra de productos (ver `CLAUDE.md`, política de auditoría). Al reiniciar el backend con un archivo `data/bd_mejorada_meta.sqlite3` nuevo (vacío), las tablas se recrean automáticamente (`CREATE TABLE IF NOT EXISTS`) y se puede volver a crear el administrador con `create`.

## 8. Qué hace y qué no hace este CLI

Hace: crear/consultar/resetear contraseña/activar/desactivar un usuario `ADMINISTRADOR` en la base auxiliar local.

No hace (fuera de alcance, ver `docs/AUTHENTICATION.md` sección 9): registro público de usuarios, roles con menos privilegios que `ADMINISTRADOR`, recuperación por correo, expiración forzada de sesiones activas al cambiar la contraseña, ni ninguna operación sobre los Excel.
