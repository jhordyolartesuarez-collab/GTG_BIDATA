# GTG.BIDATA — Guía de soporte para TI

Para el área de sistemas mientras el responsable (Jhordy Olarte, usuario JOLARTE) no está. Parte A: operar y
dar soporte. Parte B: mudar el sistema al servidor de la empresa. Escrita el 2026-11-04.

> **Regla de oro:** ante la duda, **no tocar**. Con el sistema detenido, el equipo pierde un rato de trabajo.
> Si se toca mal el Excel, se pueden perder datos. Primero hay que restablecer el servicio y después investigar.

## Contactos (completar antes de las vacaciones)

| Rol | Nombre | Contacto |
|---|---|---|
| Responsable del sistema | Jhordy Olarte (JOLARTE) | _(completar)_ |
| Reemplazo funcional durante las vacaciones | _(completar)_ | _(completar)_ |
| Soporte TI | _(completar)_ | _(completar)_ |

---

# Parte A — Operación y soporte

## A1. Qué es

GTG.BIDATA es una aplicación web interna para la base de productos SAFARI: búsqueda, edición de fichas técnicas,
fotos de control de calidad, packings, fichas TOGroup y almacén de repuestos. La usa el equipo desde la PC y
desde el celular.

- **Backend:** Python (FastAPI/uvicorn). Escucha **solo en `127.0.0.1:8000`** y nunca abre puertos de red.
- **Frontend:** página web ya compilada (`frontend\dist`). La sirve el mismo backend y también está publicada
  en Netlify.
- **Fuente de verdad:** dos archivos Excel (el XLSM de productos y el ZK). La aplicación los escribe con un
  proceso de guardado seguro: respaldo, verificación y reemplazo.
- **Base auxiliar:** SQLite (`data\bd_mejorada_meta.sqlite3`). Guarda usuarios, historial, borradores, casos,
  almacén y colas.
- **Acceso desde fuera de la oficina:** Netlify (página) → Tailscale Funnel (`/api`) → este equipo. Además hay
  un espejo de lectura en Supabase. Ver `PLAN_BUZON_SUPABASE.md`.

## A2. Dónde está cada cosa (equipo actual: `DESKTOP-QSRKNNO`)

| Pieza | Ubicación |
|---|---|
| Proyecto (código, `.env`, venv) | `C:\Users\Intel\Documents\BD_MEJORADA` |
| XLSM y ZK productivos | `C:\GTG_BIDATA_DATOS\` (variables `EXCEL_PATH` y `ZK_PATH` del `.env`) |
| Archivos temporales de guardado | `C:\GTG_BIDATA_DATOS\_TEMPORAL_GTG_BIDATA` (mismo disco que los Excel, a propósito) |
| Respaldos del XLSM (uno antes de cada guardado) | `...\BD_MEJORADA\backups\` (se conservan 20 / 90 días) |
| Base auxiliar, fotos, perfiles de Chrome | `...\BD_MEJORADA\data\` (~5 GB) |
| Logs | `...\BD_MEJORADA\logs\` → `backend.log` (aplicación) y `backend_remote_v2.log` (servidor web) |
| Imágenes de productos | OneDrive de Jhordy (`PRODUCT_IMAGES_*_DIR`) |
| Herramientas TOGroup | `Documents\TOTAL_JADEVER_UI`, `Documents\modelos_salida_linea`, `Desktop\GENERADOR_PAQUETES...` |
| Carpeta compartida (BIGDATA, copia de diseño) | `\\192.168.2.30\Productos SAFARI - Informacion` |
| Archivo **legado** (lo usa el equipo a mano; GTG nunca lo toca) | `\\192.168.2.30\Productos SAFARI - Informacion\Información de datos técnicos.xlsm` |
| Código fuente | GitHub privado `jhordyolartesuarez-collab/GTG_BIDATA`, rama `master` |

Configuración: todo está en `.env`, en la raíz del proyecto. Contiene claves: **no copiarlo, no enviarlo por
correo ni chat y no subirlo a ningún lado.**

## A3. Lo que TI NUNCA debe hacer

1. Abrir, editar, mover o renombrar el XLSM o el ZK de `C:\GTG_BIDATA_DATOS` mientras el sistema está arriba.
   Si alguien los abre en Excel, el guardado de la aplicación falla. Para consultarlos, hay que usar una copia.
2. Editar `data\bd_mejorada_meta.sqlite3` a mano o borrar nada dentro de `data\`, `backups\` o `locks\`.
3. Usar la pantalla **Administración → Conciliación** o "forzar/desbloquear" un guardado incierto. Eso lo
   resuelve solo el responsable (ver A7).
4. Cambiar de rama, hacer `git pull`, `git reset` o `git clean`, o editar archivos dentro de la carpeta del
   proyecto. La carpeta tiene que quedar en `master` y sin cambios. La única forma de actualizar es A8.
5. Ejecutar `npm run build`: equivale a desplegar.
6. Matar procesos `python.exe` o `chrome.exe` "por si acaso". Para detener, usar `DETENER_GTG.cmd`.
7. Reiniciar el equipo en horario de trabajo sin avisar al equipo.

## A4. Arrancar, ver el estado y detener

Todo se hace desde la carpeta del proyecto, con doble clic:

| Acción | Script | Notas |
|---|---|---|
| **Arrancar** | `ARRANCAR_GTG.cmd` | Levanta el backend y el Funnel. Si ya está arriba, no hace nada. Si el Funnel falla, arranca igual en modo local y lo avisa. |
| **Ver el estado** (solo lectura) | `ESTADO_GTG_BIDATA_REMOTO.cmd` | Muestra el backend, la salud, Tailscale/Funnel, si la escritura está habilitada y los candados. |
| **Detener** | `DETENER_GTG.cmd` | Cierra el Funnel y detiene el backend. No toca los Excel. |
| Diagnóstico de Tailscale (solo lectura) | `DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd` | |
| Menú con todo | `GTG.cmd` | |

**Después de reiniciar Windows el sistema NO arranca solo** (es una decisión a propósito, ver
`TAILSCALE_FUNNEL_OPERATIONS.md`). Hay que iniciar sesión con el usuario de Windows de siempre, comprobar que
Tailscale está conectado (ícono en la bandeja) y ejecutar `ARRANCAR_GTG.cmd`.

## A5. Comprobar que funciona (por el camino real del usuario)

1. **Local:** abrir `http://127.0.0.1:8000/api/health/ready`. Tiene que mostrar 200 o `ok`.
2. **Pública (lo que ve el celular).** Una prueba desde el mismo equipo da un falso "funciona", porque entra
   por la red interna de Tailscale. Hay que forzar los servidores públicos del Funnel desde Git Bash:

   ```bash
   for ip in 199.38.181.54 209.177.145.137; do
     curl -s -o /dev/null -w "$ip -> %{http_code}\n" -m 15 \
       --resolve desktop-qsrknno.tail7a3fb3.ts.net:443:$ip https://desktop-qsrknno.tail7a3fb3.ts.net/api/health/live
   done
   ```
   Las dos líneas tienen que dar `200`. Si sale `000` o un error TLS, está caído para los celulares aunque el
   Funnel diga "on". Si las IP cambiaron, consultarlas con `nslookup desktop-qsrknno.tail7a3fb3.ts.net 8.8.8.8`.
3. Lo más simple: pedirle a alguien del equipo que entre desde su celular **con datos móviles** (no por el wifi
   de la oficina).

## A6. Problemas frecuentes

| Síntoma | Causa habitual | Qué hacer |
|---|---|---|
| Nadie puede entrar, ni desde la PC | Backend detenido (reinicio, corte de luz) | `ESTADO_...cmd`; si sale INACTIVO, `ARRANCAR_GTG.cmd`. |
| En la oficina entra, desde el celular no | Funnel colgado, o recién encendido | Hacer la prueba A5.2. Después de encender el equipo, el nombre público puede tardar **hasta ~30 min** en resolver: esperar. Si sigue igual, `DETENER_GTG.cmd` y luego `ARRANCAR_GTG.cmd` (avisar antes al equipo). |
| Error 504 al abrir algo pesado | Netlify corta a los 26 s | Normal en informes o lotes grandes: la app reintenta sola. Si se repite con todo, el backend está lento o caído (fila 1). |
| "El archivo está abierto / en uso" al guardar | Alguien abrió el XLSM o el ZK en Excel | Encontrar quién y pedirle que lo cierre. **No** matar Excel en el equipo. Reintentar el guardado. |
| Aviso de **conciliación pendiente** / guardado bloqueado | Un guardado quedó en estado incierto | **No hacer nada en el sistema.** Se puede seguir consultando. Avisar al responsable. Ver `RECONCILIATION_INCIDENT_RUNBOOK.md` (solo los pasos de lectura). |
| Usuario olvidó la contraseña | — | En el equipo servidor: `CREAR_ADMINISTRADOR.cmd reset-password --username USUARIO`. Sirve para cualquier usuario, no solo administradores. Pide la contraseña nueva oculta (mínimo 8 caracteres); hay que dársela al usuario en persona. |
| Desactivar a alguien (por ejemplo, si se fue de la empresa) | — | `CREAR_ADMINISTRADOR.cmd deactivate --username USUARIO`. |
| Usuario nuevo | — | `backend\.venv\Scripts\python.exe backend\scripts\crear_usuario.py --help`. Hoy los dispositivos se aprueban solos al ingresar con la contraseña correcta. |
| Fichas TOGroup o Copilot "trabado" | Chrome/Copilot sin sesión, o lote atascado | No es urgente: el resto del sistema sigue funcionando. Esperar al responsable. Si Copilot pide iniciar sesión, hacerlo con la cuenta indicada por el responsable. |
| Disco casi lleno | Fotos y respaldos | Avisar. No borrar `data\` ni `backups\`. |
| "database is locked" | Una operación larga en curso | Esperar 1–2 min y reintentar. Si se repite durante más de 15 min, revisar `logs\backend.log`. |

Para revisar errores, abrir `logs\backend.log` y buscar `ERROR` o ` 500 ` cerca de la hora del problema.

## A7. Emergencia: frenar toda escritura

Usar **solo** si se sospecha que la aplicación está dañando datos (por ejemplo, el Excel queda corrupto o
aparecen valores raros después de guardar). Pasos:

1. Editar `.env` y poner `WRITE_ENABLED=false`. Anotar el valor anterior (`true`).
2. `DETENER_GTG.cmd` y después `ARRANCAR_GTG.cmd`.
3. La aplicación sigue mostrando todo, pero los guardados responden "escritura deshabilitada" sin tocar los
   Excel. Avisar al responsable.

Para volver atrás, poner `WRITE_ENABLED=true` y reiniciar igual. Hay respaldos del XLSM anteriores a cada
guardado en `backups\`. **No restaurarlos a mano**: la restauración la hace el responsable, porque hay que
cuidar la cadena de versiones.

Si se sospecha un acceso no autorizado: `DETENER_GTG.cmd` corta el acceso de inmediato. Ver
`REMOTE_INCIDENT_RESPONSE.md`.

## A8. Actualizaciones de la aplicación

**Durante las vacaciones no se actualiza**, salvo que el responsable lo pida. Si lo pide:

- `ACTUALIZAR_DESDE_GITHUB.cmd`: baja lo último de `master`, pide escribir `SI`, guarda una rama
  `respaldo-<commit>` más una copia de la base auxiliar en `%USERPROFILE%\respaldo_gtg`, compila y arranca. Si
  la compilación falla, vuelve solo a la versión anterior. Hacerlo **fuera del horario de trabajo** y luego
  repetir la prueba A5.
- Guía detallada: `GUIA_ACTUALIZAR_PC.md`.

## A9. Respaldos que conviene que TI incluya en su copia

- `C:\GTG_BIDATA_DATOS\` (los dos Excel productivos).
- `...\BD_MEJORADA\data\bd_mejorada_meta.sqlite3` (base auxiliar). Para copiarla en caliente, usar una copia
  consistente (el backup de SQLite o un snapshot VSS), no una copia de archivo en medio de una escritura.
- `...\BD_MEJORADA\.env` (en un lugar protegido: tiene claves).
- `...\BD_MEJORADA\data\` completo si hay espacio (fotos de control de calidad).

---

# Parte B — Migración al servidor de la empresa

Objetivo: que GTG.BIDATA corra en un equipo que no se apague. Hoy corre en la PC de Jhordy, que se apaga de
noche, y por eso cada mañana el acceso desde los celulares tarda en volver.

## B1. Requisitos del servidor (para confirmar con TI)

| Requisito | Por qué |
|---|---|
| **Windows** (Server 2019 o superior, o Windows 10/11 Pro) | Scripts `.cmd`, candados de archivo de Windows, Chrome/Selenium. Linux exigiría adaptar código. **No necesita Excel instalado.** |
| Python **3.10**, Node.js **24**, Git, Google Chrome | Mismas versiones que el equipo actual. |
| ≥ 8 GB de RAM, ≥ 30 GB libres en disco local | ~6 GB de datos hoy, más respaldos y crecimiento de fotos. |
| Sin suspensión; Windows Update fuera de horario (con reinicio programado conocido) | Después de cada reinicio hay que arrancar (A4) o tener el arranque automático (B4). |
| **Un usuario de Windows fijo, con la sesión siempre iniciada** | Chrome/Copilot y el recolector de repuestos usan perfiles con sesión iniciada. |
| Acceso a `\\192.168.2.30\Productos SAFARI - Informacion` | BIGDATA y la copia de diseño. |
| Salida a internet (443) hacia GitHub, Supabase, Netlify, Microsoft Copilot, Anthropic y Tailscale | El servidor no necesita puertos de entrada abiertos. |
| Permiso para instalar **Tailscale** (o que TI publique una URL HTTPS equivalente) | Acceso desde los celulares. |

**Preguntas pendientes para TI:** sistema operativo, RAM y disco; forma de acceso (Escritorio remoto o
instalación de TI); si está en la misma red que `192.168.2.30`; si se permite Tailscale y una sesión siempre
iniciada; ventana de mantenimiento y reinicios.

## B2. Decisiones del responsable antes de mudar

- **Imágenes de productos (OneDrive):** sincronizar OneDrive en el servidor con alguna cuenta, o mover esas
  carpetas a la red y cambiar `PRODUCT_IMAGES_*_DIR`.
- **Cuenta para Copilot y togroup/AMS** en el Chrome del servidor.
- **Cuenta de Tailscale** con la que se registra el servidor (la misma del tailnet actual).
- Fecha y hora del corte (fuera de horario), y aviso al equipo.

## B3. Pasos (en paralelo: la PC actual sigue sirviendo hasta el corte)

**Preparación (sin cortar nada):**
1. En el servidor, instalar Python 3.10, Node 24, Git, Chrome y Tailscale. Desactivar la suspensión.
2. `git clone` del repositorio privado en, por ejemplo, `C:\GTG_BIDATA\BD_MEJORADA` (rama `master`).
3. `python -m venv backend\.venv`, después `backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt`
   y por último `cd frontend` y `npm ci`.
4. Copiar las herramientas externas (`TOTAL_JADEVER_UI` con su `.venv`, `modelos_salida_linea`,
   `GENERADOR_PAQUETES...`). Los `.venv` de Python suelen tener que recrearse en el equipo nuevo.
5. Crear el `.env` del servidor a partir del actual. Cambiar **todas las rutas** que empiezan con
   `C:\Users\Intel\...` o `C:\GTG_BIDATA_DATOS` por las del servidor (`EXCEL_PATH`, `ZK_PATH`,
   `PRODUCTION_ROOT`, `PRODUCTION_ZK_PATH`, `TEMP_DIR`, `BACKUP_DIR`, `LOG_DIR`, `LOCK_DIR`, `DATA_DIR`,
   `META_DB_PATH`, `PRODUCT_IMAGES_*`, `TOGROUP_*`, `GENERADOR_PAQUETES_DIR`, `COPILOT_CHROME_PROFILE_DIR`).
   **`TEMP_DIR` tiene que estar en el mismo disco que los Excel.**
6. Ensayo con **copias** de los Excel y de la base, con `WRITE_ENABLED=false`: arrancar, entrar desde el
   navegador del servidor (`http://127.0.0.1:8000`) y revisar búsqueda, fichas y fotos.
7. Unir el servidor a Tailscale y anotar su nombre nuevo `<servidor>.<tailnet>.ts.net`.

**Corte (fuera de horario, con el responsable o con su autorización explícita):**
8. En la PC vieja, `DETENER_GTG.cmd`. A partir de acá nadie puede guardar.
9. Copiar a su lugar en el servidor: `C:\GTG_BIDATA_DATOS\*`, `data\` (base auxiliar, fotos, importaciones;
   los perfiles de Chrome conviene recrearlos iniciando sesión de nuevo), `backups\` y el `.env` ya adaptado.
   Comparar los hashes de los dos Excel antes y después de copiar (`certutil -hashfile ARCHIVO SHA256`).
10. Volver a poner `WRITE_ENABLED` igual que en la PC vieja (`true`). Ejecutar `ARRANCAR_GTG.cmd` en el
    servidor.
11. **Cambiar la URL pública:** en `netlify.toml` (`to = "https://<nombre-nuevo>/api/:splat"`), vía PR y
    redespliegue de Netlify. También hay que actualizar la prueba A5 y los documentos que mencionan
    `desktop-qsrknno`.
12. Iniciar sesión en Chrome/Copilot y en togroup con las cuentas acordadas (el sistema lo pide la primera
    vez).
13. Verificar: prueba A5 con el nombre nuevo, ingreso desde un celular con datos móviles, un guardado real
    chico, y que el hash del XLSM cambie y quede registrado en el historial.

**Vuelta atrás** (si algo falla en el corte): detener el servidor, volver `netlify.toml` al nombre anterior y
arrancar la PC vieja. Si en el servidor se guardó algo, primero copiar de vuelta los Excel y la base
(comparando hashes).

## B4. Después de la mudanza

- **Arranque automático (opcional, lo decide el responsable):** una tarea programada de Windows "al iniciar
  sesión" del usuario fijo que ejecute `ARRANCAR_GTG.cmd`. Hoy no existe a propósito, porque en la PC personal
  se quería decidir cada publicación a mano. En un servidor dedicado tiene sentido.
- Actualizar la sección "Dónde está cada cosa" (A2) de esta guía con las rutas reales del servidor.
- Dejar la PC vieja como respaldo apagado durante unas semanas, sin desinstalar nada.

## Referencias

`REGLAS_ANTES_DE_CADA_PROMPT.md` (reglas que nacen de caídas reales) · `TAILSCALE_FUNNEL_OPERATIONS.md` ·
`REMOTE_INCIDENT_RESPONSE.md` · `RECONCILIATION_INCIDENT_RUNBOOK.md` · `GUIA_ACTUALIZAR_PC.md` ·
`DEVICE_AUTHORIZATION.md` · `PLAN_BUZON_SUPABASE.md` · `INDEX.md` (mapa de todos los documentos).
