# GTG.BIDATA — Manual técnico del sistema

**Para:** el equipo de TI, y para cualquier persona o sesión de Claude que tenga que operar el sistema sin el
responsable. **Responsable:** Jhordy Olarte (usuario JOLARTE). **Versión:** 2026-11-06, verificado contra el
equipo real (`DESKTOP-QSRKNNO`) y el código de `master` (`efd29ca`). Reemplaza a `GUIA_SOPORTE_TI.md` (PR #87)
y a la guía para Claude (PR #96), que quedan integradas acá.

> **Regla de oro: ante la duda, NO tocar.** Un sistema detenido le cuesta al equipo un rato de trabajo. Un
> Excel tocado mal puede costar datos. Primero se restablece el servicio y después se investiga, siempre
> con evidencia (comando + resultado), nunca con suposiciones.

## Contactos (completar)

| Rol | Nombre | Contacto |
|---|---|---|
| Responsable del sistema | Jhordy Olarte (JOLARTE) | _(completar)_ |
| Reemplazo funcional | _(completar)_ | _(completar)_ |
| Soporte TI | _(completar)_ | _(completar)_ |

## Índice

1. Ficha rápida (una página)
2. Arquitectura y diagrama
3. Dónde está cada cosa
4. Qué pasa si se apaga
5. Cómo encenderlo y activarlo
6. Cómo comprobar que funciona
7. Cómo detenerlo y reiniciarlo bien
8. Caídas: diagnóstico paso a paso
9. Catálogo de errores
10. Emergencias
11. Usuarios y accesos
12. Respaldos y datos
13. Lo que TI nunca debe hacer
14. Actualizaciones (despliegue)
15. Funciones del sistema (pantallas, roles, API)
16. Flujos internos
17. Riesgos conocidos y mejoras recomendadas
18. Migración a un servidor de la empresa
- Anexo A — Para una sesión de Claude
- Anexo B — Referencias

---

## 1. Ficha rápida

| Pregunta | Respuesta |
|---|---|
| ¿Qué es? | Aplicación web interna de SAFARI para la base de productos (fichas técnicas, fotos de control de calidad, packings, fichas TOGroup, almacén de repuestos). |
| ¿Dónde corre? | En la PC `DESKTOP-QSRKNNO` (Windows 11 Pro), con el usuario de Windows **CALIDAD**. Carpeta: `C:\Users\Intel\Documents\BD_MEJORADA`. |
| ¿Cómo entran los usuarios? | En la oficina: `http://127.0.0.1:8000` desde esa PC. Desde fuera y desde el celular: `https://gtg-bidata.netlify.app` o `https://desktop-qsrknno.tail7a3fb3.ts.net` (Tailscale Funnel). |
| ¿Arranca solo? | **Solo si alguien inicia sesión en Windows** con el usuario CALIDAD. Windows no inicia sesión solo, porque `AutoAdminLogon=0`. Al iniciar sesión, el acceso directo de Inicio `GTG.BIDATA.lnk` ejecuta `ARRANCAR_GTG.cmd`. |
| ¿Cómo lo enciendo? | Encender la PC, iniciar sesión como CALIDAD, esperar la ventana "GTG.BIDATA EN EJECUCION". Si no aparece, doble clic en `ARRANCAR_GTG.cmd`. Detalle en §5. |
| ¿Cómo sé que funciona? | Abrir `http://127.0.0.1:8000/api/health/live` en esa PC (tiene que responder) y pedirle a alguien que entre desde el celular **con datos móviles**. Detalle en §6. |
| ¿Cómo lo apago? | `DETENER_GTG.cmd`. **Nunca** cerrar la ventana minimizada "GTG.BIDATA - remoto", ni cerrar la sesión de Windows: las dos cosas apagan el sistema. |
| ¿Dónde veo errores? | `logs\backend.log`, `logs\tiempos_peticiones.log` y `logs\backend_remote_v2.log`. Detalle en §9. |
| ¿Se pierden datos si se corta la luz? | No en condiciones normales: cada guardado hace un respaldo y un reemplazo atómico. Si se corta justo durante un guardado, el sistema lo marca para **conciliación** y bloquea los guardados hasta que el responsable lo revise (§10). |

---

## 2. Arquitectura

```mermaid
flowchart LR
  subgraph Usuarios
    PC["PC de la oficina<br/>http://127.0.0.1:8000"]
    CEL["Celulares / fuera de la oficina"]
  end
  subgraph Internet
    NET["Netlify<br/>gtg-bidata.netlify.app<br/>(página + proxy /api)"]
    FUN["Tailscale Funnel<br/>2 relays públicos<br/>desktop-qsrknno.tail7a3fb3.ts.net"]
    SUP["Supabase<br/>(espejo de lectura + buzón)"]
    GH["GitHub privado<br/>GTG_BIDATA (código)"]
    EXT["togroup.com · AMS · Microsoft Copilot<br/>(fuentes de fichas)"]
  end
  subgraph Servidor["PC servidora DESKTOP-QSRKNNO · usuario CALIDAD"]
    TS["Servicio Tailscale<br/>(arranca solo)"]
    BE["Backend FastAPI/uvicorn<br/>127.0.0.1:8000<br/>(ventana minimizada 'GTG.BIDATA - remoto')<br/>sirve también la página compilada"]
    DB[("Base auxiliar SQLite<br/>data\bd_mejorada_meta.sqlite3")]
    XL[("XLSM productivo + ZK<br/>C:\GTG_BIDATA_DATOS")]
    FILES[("data: fotos, importaciones<br/>backups · logs")]
    CH["Chrome de Selenium<br/>Copilot · recolector · bot TOGroup"]
  end
  SMB[("Carpeta de red<br/>\\192.168.2.30\Productos SAFARI")]
  OD[("OneDrive de Jhordy<br/>imágenes de productos")]

  CEL --> NET --> FUN
  CEL --> FUN
  FUN --> TS --> BE
  PC --> BE
  BE --> DB
  BE --> XL
  BE --> FILES
  BE -. "reflejo, nunca bloquea" .-> SUP
  NET -. "si la PC no responde: solo lectura" .-> SUP
  BE --> CH --> EXT
  BE --> SMB
  BE --> OD
  GH -. "ACTUALIZAR_DESDE_GITHUB.cmd" .-> BE
```

| Pieza | Tecnología / versión | Notas |
|---|---|---|
| Backend | Python 3.10.11, FastAPI + uvicorn | Escucha **solo** en `127.0.0.1:8000`; nunca abre puertos de red. Sirve también la página compilada (`frontend\dist`). |
| Frontend | React + Vite + AG Grid, Node v24.13.1 | Se compila en el despliegue. `npm run build` **equivale a desplegar**. |
| Fuente de verdad | XLSM con macros (hoja `BD_PRODUCTOS`) + `ZK_ORDENAMIENTO.xlsx` | Solo los escribe el proceso de guardado seguro (§16.1). |
| Base auxiliar | SQLite | Usuarios, sesiones, historial de operaciones, borradores, lotes TOGroup, casos, almacén y colas. |
| Acceso remoto | Tailscale 1.102.2, Funnel | Publica únicamente `127.0.0.1:8000`. |
| Netlify | `netlify.toml` | Sirve la página y reenvía `/api/*` al Funnel. Corta las peticiones a los ~26 s. |
| Supabase | `SUPABASE_URL` en `.env` | Espejo de lectura y buzón. Un guardado **nunca** depende de Supabase. |
| Automatizaciones | Chrome + Selenium | Copilot (fichas), recolector de repuestos (AMS/togroup) y bot TOGroup (`Documents\TOTAL_JADEVER_UI\bot_togroup.py`, fuera del repositorio). |
| Código | GitHub privado `jhordyolartesuarez-collab/GTG_BIDATA`, rama `master` | La carpeta del servidor es un clon de `master`. |

---

## 3. Dónde está cada cosa (equipo actual)

| Pieza | Ubicación |
|---|---|
| Proyecto (código, `.env`, entorno Python) | `C:\Users\Intel\Documents\BD_MEJORADA` |
| XLSM productivo | `C:\GTG_BIDATA_DATOS\Información de datos técnicos.xlsm` (`EXCEL_PATH`) |
| ZK | `C:\GTG_BIDATA_DATOS\ZK_ORDENAMIENTO.xlsx` (`ZK_PATH`) |
| Temporales de guardado | `C:\GTG_BIDATA_DATOS\_TEMPORAL_GTG_BIDATA` (`TEMP_DIR`). Tiene que estar en el mismo disco que los Excel para que el reemplazo sea atómico. |
| Respaldos del XLSM (uno antes de cada guardado) | `...\BD_MEJORADA\backups` (hoy hay 125 archivos y ~317 MB) |
| Base auxiliar | `...\BD_MEJORADA\data\bd_mejorada_meta.sqlite3` |
| Fotos, importaciones y perfiles de Chrome | `...\BD_MEJORADA\data\` (hoy ~5,5 GB) |
| Logs | `...\BD_MEJORADA\logs\` |
| Candados de guardado | `...\BD_MEJORADA\locks\` |
| Imágenes de productos | OneDrive de Jhordy (`PRODUCT_IMAGES_SAFARI_DIR`, `PRODUCT_IMAGES_AUTOPARTES_DIR`) |
| Herramientas TOGroup | `Documents\TOTAL_JADEVER_UI` (bot + `config.json`) y `Desktop\GENERADOR_PAQUETES_FICHAS` |
| Carpeta de red (BIGDATA, copia para diseño) | `\\192.168.2.30\Productos SAFARI - Informacion` |
| Archivo **legado** (lo usa el equipo a mano; GTG nunca lo escribe) | `\\192.168.2.30\...\Información de datos técnicos.xlsm` (`LEGACY_EXCEL_PATH`) |
| Configuración | `.env` en la raíz del proyecto. **Contiene claves: no copiarlo, no enviarlo, no subirlo.** |
| Disco | C: con ~296 GB libres de 465 GB (2026-11-06) |

---

## 4. Qué pasa si se apaga

```mermaid
flowchart TD
  A["Corte de luz / reinicio de Windows / apagado"] --> B{"¿La PC vuelve a encender sola?"}
  B -- "No (depende de la BIOS: 'restore on AC power loss')" --> X["Sistema caído hasta que alguien la encienda"]
  B -- Sí --> C["Windows queda en la pantalla de inicio de sesión<br/>(AutoAdminLogon=0)"]
  C --> D{"¿Alguien inicia sesión como CALIDAD?"}
  D -- No --> X2["Sistema caído.<br/>Tailscale sí arranca (servicio), pero no hay backend"]
  D -- Sí --> E["Inicio de Windows ejecuta GTG.BIDATA.lnk → ARRANCAR_GTG.cmd"]
  E --> F{"¿Tailscale conectado?"}
  F -- Sí --> G["LOCAL + REMOTO en ~1 min<br/>(el nombre público puede tardar hasta ~30 min en volver a resolver)"]
  F -- No --> H["Solo LOCAL: la oficina sí entra, los celulares no"]
```

| Situación | Qué ve el usuario | ¿Se pierden datos? | Cómo vuelve |
|---|---|---|---|
| **Corte de luz o apagado** | Nadie entra: ni la oficina ni los celulares. Netlify puede mostrar la app en **solo lectura** (Supabase). | No. Si justo había un guardado en curso, queda para conciliación (§10.3). | Encender la PC, iniciar sesión como CALIDAD y verificar (§5, §6). |
| **Reinicio por Windows Update** | Igual que un corte. | No. | Igual: alguien tiene que iniciar sesión. Conviene programar los reinicios fuera de horario. |
| **Cerrar la sesión de Windows** (o "cambiar de usuario" y cerrarla) | Se cae todo: el backend vive en la sesión de CALIDAD. | No. | Volver a iniciar sesión (se arranca solo) o ejecutar `ARRANCAR_GTG.cmd`. |
| **Cerrar la ventana minimizada "GTG.BIDATA - remoto"** | Se cae todo: esa ventana **es** el backend. | No. | `ARRANCAR_GTG.cmd`. |
| **Bloquear la pantalla** (Win+L) | Nada: sigue funcionando. | — | — |
| **Suspensión o hibernación** | Se cae mientras duerme. Hoy están en "nunca". | No. | Despertar la PC; si el Funnel no responde, ver §8. |
| **Internet caído en la oficina** | La oficina sigue entrando por `127.0.0.1`; los celulares no. Copilot, TOGroup y Supabase se detienen. | No. | Vuelve solo cuando vuelve internet; verificar el Funnel (§6). |
| **Un relay del Funnel falla** (pasó el 2026-11-06 con `199.38.181.54`) | Errores intermitentes en los celulares (~1 de cada 2 conexiones). La mascota muestra "error 500". | No. | Suele volver solo. Si dura, `DETENER_GTG.cmd` + `ARRANCAR_GTG.cmd` fuera de horario. |
| **Netlify caído** | La URL de Netlify no carga; la del Funnel sí. | No. | Usar la URL del Funnel mientras tanto. |
| **Supabase caído** | Nada visible: el espejo se pone al día después. | No. | Solo. |
| **Carpeta de red `192.168.2.30` caída** | Fallan BIGDATA y la copia para diseño; el resto funciona (los Excel productivos están en `C:`). | No. | Sola, al volver la red. |
| **Disco lleno** | Los guardados fallan (`BACKUP_FAILED` / `TEMP_WRITE_FAILED`) sin tocar el Excel. | No. | Liberar espacio **fuera** de `data\` y `backups\`, y avisar al responsable. |

---

## 5. Cómo encenderlo y activarlo

### 5.1 Desde la PC apagada (paso a paso)

1. Encender la PC `DESKTOP-QSRKNNO`.
2. Iniciar sesión en Windows con el usuario **CALIDAD**.
3. Esperar 1–2 minutos: se abre sola una ventana negra **"GTG.BIDATA EN EJECUCION"**, que muestra el modo
   (LOCAL + REMOTO) y las URL. Se puede cerrar esa ventana. **No** se debe cerrar la otra, la minimizada
   "GTG.BIDATA - remoto".
4. Si no apareció, abrir la carpeta `C:\Users\Intel\Documents\BD_MEJORADA` y hacer doble clic en
   **`ARRANCAR_GTG.cmd`**. Si el sistema ya estaba arriba, no relanza nada.
5. Verificar (§6). Recién encendida la PC, el acceso desde los celulares puede tardar **hasta ~30 minutos** en
   volver: es el DNS público del Funnel, no una falla.

### 5.2 Qué hace `ARRANCAR_GTG.cmd` por dentro

```mermaid
flowchart TD
  S["ARRANCAR_GTG.cmd"] --> P{"¿Puerto 8000 ya escuchando?"}
  P -- Sí --> OK["'YA estaba en ejecución' — no relanza"]
  P -- No --> R["INICIAR_GTG_BIDATA_REMOTO.cmd"]
  R --> C1{"¿Existen backend\.venv, frontend\dist y .env?"}
  C1 -- No --> E1["ERROR y sale (código 1)"]
  C1 -- Sí --> C2{"¿Tailscale Running y Online, con MagicDNS?"}
  C2 -- No --> L["Sigue en modo LOCAL:<br/>INICIAR_BD_MEJORADA_PRODUCCION.cmd"]
  C2 -- Sí --> U["Arranca uvicorn en una ventana minimizada<br/>'GTG.BIDATA - remoto' (log: logs\backend_remote_v2.log)"]
  U --> H{"¿/api/health/live = 200?"}
  H -- No --> E2["ERROR: detiene lo que inició y sale"]
  H -- Sí --> F["Activa Funnel solo hacia 127.0.0.1:8000"]
  F --> V["Prueba la URL pública → 'Verificación remota: OK'<br/>(o ADVERTENCIA si todavía no resuelve)"]
  L --> OK2["Modo LOCAL (el remoto quedó sin activar)"]
```

### 5.3 Otros scripts de operación (en la carpeta del proyecto, doble clic)

| Script | Para qué | ¿Cambia algo? |
|---|---|---|
| `ARRANCAR_GTG.cmd` | Encender (local + remoto, con caída a solo local) | Sí, arranca |
| `DETENER_GTG.cmd` | Apagar: primero el Funnel, luego el backend. No toca los Excel. | Sí, detiene |
| `GTG.cmd` | Menú con todo: iniciar, estado, detener, remoto, fuentes | Según la opción |
| `ESTADO_GTG_BIDATA_REMOTO.cmd` | Estado: backend, salud, Tailscale/Funnel, escritura habilitada, candados | No (solo lee) |
| `DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd` | Diagnóstico de Tailscale | No (solo lee) |
| `INSPECTOR_CONEXION.cmd` | Monitor permanente: backend, **cada relay** del Funnel, Netlify y Supabase cada 30 s, con pitido al caer o volver | No (solo lee) |
| `MEDIR_RENDIMIENTO_GTG.cmd` | Mediciones de rendimiento | No (solo lee) |
| `ACTUALIZAR_DESDE_GITHUB.cmd` | Desplegar una versión nueva (§14) | Sí: reinicia |

La tarea programada `\ARRANCAR_GTG` existe, pero es "Solo a petición": **no** se dispara sola.

---

## 6. Cómo comprobar que funciona

Se comprueba siempre **por el camino real del usuario**. Una prueba hecha desde la misma PC contra la URL
`.ts.net` da un **falso OK**, porque entra por la red interna de Tailscale.

1. **Local:** en la PC servidora, abrir `http://127.0.0.1:8000/api/health/live`. Tiene que responder
   `"vivo": true`. `http://127.0.0.1:8000/api/health/ready` dice además:
   - `listo`: los dos Excel están accesibles;
   - `escritura_habilitada`;
   - `cache_activa`.

   Si `listo` es `false`, el backend está arriba pero no encuentra el XLSM o el ZK: revisar
   `C:\GTG_BIDATA_DATOS`.
2. **Pública, relay por relay** (Git Bash en la PC servidora):

   ```bash
   nslookup desktop-qsrknno.tail7a3fb3.ts.net 8.8.8.8      # IP públicas actuales
   for ip in 199.38.181.54 209.177.145.137; do
     curl -s -o /dev/null -w "$ip -> %{http_code}\n" -m 15 \
       --resolve desktop-qsrknno.tail7a3fb3.ts.net:443:$ip https://desktop-qsrknno.tail7a3fb3.ts.net/api/health/live
   done
   ```
   Las dos tienen que dar `200`. Un `000` en una de ellas significa que ~1 de cada 2 conexiones de los
   celulares falla.
3. **Monitor permanente:** `INSPECTOR_CONEXION.cmd` hace lo anterior más Netlify y Supabase cada 30 s, y anota
   cada caída y cada vuelta en `logs\inspector_conexion.log`.
4. **Prueba humana:** pedirle a alguien que entre desde su celular **con datos móviles**, no por el wifi de la
   oficina.

---

## 7. Cómo detenerlo y reiniciarlo bien

- **Detener:** `DETENER_GTG.cmd`. Apaga primero el Funnel y después el backend. No toca los Excel.
- **Reiniciar:** `DETENER_GTG.cmd`, esperar a que termine, y luego `ARRANCAR_GTG.cmd`. Después, verificar (§6).
- **Cuándo:** fuera del horario de trabajo, o avisando antes al equipo. Un reinicio corta a quien está
  trabajando, y si hay un guardado en curso, ese guardado falla.
- Antes de reiniciar, comprobar que no haya un envío a Copilot en curso: la pantalla Fichas TOGroup muestra
  "Sin envíos en curso — es seguro reiniciar el backend".
- **Nunca** matar `python.exe` ni `chrome.exe` desde el Administrador de tareas "por si acaso".

---

## 8. Caídas: diagnóstico paso a paso

```mermaid
flowchart TD
  Q["Reportan que 'no funciona'"] --> A{"En la PC servidora:<br/>¿http://127.0.0.1:8000/api/health/live responde?"}
  A -- No --> B{"¿La PC está encendida y con sesión de CALIDAD iniciada?"}
  B -- No --> B1["Encender / iniciar sesión (§5.1)"]
  B -- Sí --> B2["ARRANCAR_GTG.cmd.<br/>Si da ERROR, leer el mensaje y logs\backend_remote_v2.log"]
  A -- Sí --> C{"¿Falla desde la oficina o solo desde los celulares?"}
  C -- "También la oficina" --> D["Problema de la aplicación:<br/>ver el error exacto en pantalla y el catálogo (§9)"]
  C -- "Solo los celulares" --> E{"Prueba relay por relay (§6.2)"}
  E -- "Los dos 000" --> E1{"¿PC encendida hace < 30 min?"}
  E1 -- Sí --> E2["Esperar: el DNS público tarda en volver"]
  E1 -- No --> E3["Tailscale: ícono de la bandeja / DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd.<br/>Si sigue: DETENER_GTG + ARRANCAR_GTG fuera de horario"]
  E -- "Uno 000, otro 200" --> F["Relay del Funnel intermitente (lado de Tailscale).<br/>Suele volver solo; dejar INSPECTOR_CONEXION.cmd registrando"]
  E -- "Los dos 200" --> G{"¿Entran por Netlify?"}
  G -- Sí --> G1["Probar la URL directa del Funnel.<br/>Si esa anda: es Netlify (504 a los ~26 s = operación pesada)"]
  G -- No --> G2["Pedir captura del error y revisar el catálogo (§9)"]
```

### Síntomas frecuentes

| Síntoma | Causa habitual | Qué hacer |
|---|---|---|
| Nadie entra, ni desde la PC | Backend detenido (corte, reinicio, sesión cerrada, ventana cerrada) | `ESTADO_GTG_BIDATA_REMOTO.cmd`; si dice INACTIVO, `ARRANCAR_GTG.cmd`. |
| La oficina entra; los celulares no | Funnel colgado, PC recién encendida o relay caído | Prueba §6.2. Esperar hasta ~30 min tras encender. Si sigue, reiniciar fuera de horario. |
| Celulares con fallas a ratos; la mascota dice "error 500" | Un relay del Funnel falla (comprobado el 2026-11-06: el backend no registró ningún 5xx) | Prueba §6.2 y `INSPECTOR_CONEXION.cmd`. No es un error del código. |
| Error 504 al abrir algo pesado | Netlify corta a los ~26 s | Normal en informes o lotes grandes: la app reintenta. Si pasa con todo, el backend está lento o caído. |
| "El archivo está abierto" al guardar | Alguien abrió el XLSM o el ZK en Excel | Encontrar quién y pedir que lo cierre. **No** matar Excel en la PC. Reintentar. |
| Aviso de **conciliación pendiente** / guardados bloqueados | Un guardado quedó en estado incierto | **No hacer nada en el sistema.** Se puede seguir consultando. Avisar al responsable (§10.3). |
| "database is locked" | Una operación larga en curso | Esperar 1–2 min. Si se repite durante más de 15 min, revisar `logs\backend.log`. |
| Fichas TOGroup o Copilot trabado / "pide iniciar sesión" | Chrome de Copilot o del recolector sin sesión; togroup pide verificar el dispositivo | No es urgente: el resto funciona. Iniciar sesión en esa ventana de Chrome con la cuenta que indique el responsable (captcha y código por correo: lo hace una persona). |
| Disco casi lleno | Fotos y respaldos (no se borran solos) | Avisar. No borrar `data\` ni `backups\`. |
| Usuario sin acceso / contraseña olvidada | — | §11. |

---

## 9. Catálogo de errores

### 9.1 Dónde mirar

| Archivo (`logs\`) | Qué tiene |
|---|---|
| `backend.log` | Log de la aplicación: errores (`ERROR`), avisos y tracebacks con número de referencia. **Solo** recibe el logger `bd_mejorada` (ver §17). |
| `tiempos_peticiones.log` | Una línea por petición: `fecha hora MÉTODO ruta STATUS ...`. Es **la prueba** de si el backend respondió 5xx. Contar errores de hoy: `awk '$1=="2026-11-06" && $5 ~ /^5/' logs/tiempos_peticiones.log`. |
| `backend_remote_v2.log` | Salida del servidor web (uvicorn) del modo remoto. |
| `togroup_batch_<id>.log` | Scraping de cada lote TOGroup. |
| `chromedriver_*.log` | Automatizaciones con Chrome. |
| `inspector_conexion.log` | Caídas y vueltas detectadas por el inspector. |
| `funnel_state_previo.txt` | Evidencia del estado del Funnel antes de cada arranque. |

Cuando un usuario ve "Error inesperado [referencia abc123…]", buscar esa referencia en `backend.log`.

### 9.2 Errores de guardado (`save_error_catalog.py`)

| Código | Qué significa | ¿Reintentar? | ¿El Excel pudo cambiar? | Acción |
|---|---|---|---|---|
| `SOURCE_FILE_IN_USE` | El archivo está abierto en Excel | Sí | No | Cerrar Excel en todas las PC y "Comprobar nuevamente" |
| `SOURCE_PERMISSION_DENIED` | Sin permiso para reemplazar el archivo | No | No | Revisión administrativa |
| `SOURCE_CHANGED` | El archivo cambió mientras se preparaba el guardado | No | No | Nueva auditoría |
| `SOURCE_UNAVAILABLE` | El archivo productivo no está disponible | Sí | No | Revisar la ruta y el disco |
| `NETWORK_UNAVAILABLE` | La carpeta de red no responde | Sí | No | Comprobar nuevamente |
| `ZK_UNAVAILABLE` / `ZK_CHANGED` | ZK no disponible / cambió | Sí / No | No | Comprobar / nueva auditoría |
| `BACKUP_FAILED` | No se pudo crear el respaldo (por ejemplo, disco lleno) | Sí | No | Revisión administrativa |
| `TEMP_WRITE_FAILED` / `TEMP_VERIFICATION_FAILED` | Falló el temporal / su verificación | Sí / No | No | Revisión administrativa |
| `ATOMIC_REPLACE_FAILED` | No se pudo confirmar el reemplazo final | No | **Sí** | **Conciliación** |
| `ROLLBACK_FAILED` | Tampoco se pudo confirmar la restauración | No | **Sí** | **Conciliación** |
| `POST_VALIDATION_FAILED` | La verificación posterior no coincidió | No | **Sí** | **Conciliación** |
| `HISTORY_WRITE_FAILED` | El cambio se aplicó pero el historial no se completó | No | **Sí** | **Conciliación** |
| `LOCK_CONFLICT` | Hay otro guardado en curso | Sí | No | Esperar y comprobar |
| `PREVIEW_EXPIRED` / `PREVIEW_CONSUMED` | La auditoría caducó (30 min) o ya se usó | No | No | Nueva auditoría |
| `PENDING_RECONCILIATION` | Hay una operación pendiente de revisión | No | No | Esperar al responsable |
| `MAINTENANCE_IN_PROGRESS` | Mantenimiento de integridad en curso | No | No | Esperar |
| `UNEXPECTED_ERROR` | Error inesperado | No | **Sí** | Revisión administrativa (buscar la referencia en el log) |

> "WinError 5" al reemplazar el archivo **no** significa falta de permisos: significa que el destino estaba
> abierto por otro programa. No hay que afirmar causas que no se puedan demostrar.

### 9.3 Errores generales de la API (`core/exceptions.py`, 56 tipos)

| HTTP | Códigos más comunes | Significado |
|---|---|---|
| 401 | `NO_AUTENTICADO`, `SESION_EXPIRADA`, `CREDENCIALES_INVALIDAS`, `CUENTA_BLOQUEADA` | Hay que volver a iniciar sesión. `CUENTA_BLOQUEADA` = demasiados intentos fallidos (bloqueo temporal). |
| 403 | `ACCESO_DENEGADO`, `DISPOSITIVO_NO_AUTORIZADO`, `CAMBIO_DE_CONTRASENA_REQUERIDO`, `DRY_RUN_NO_DISPONIBLE` | El rol no alcanza; el dispositivo no está aprobado; o tiene contraseña temporal y debe cambiarla. |
| 404 | `PRODUCTO_NO_ENCONTRADO`, `PREVIEW_NO_ENCONTRADO`, `IMAGEN_NO_ENCONTRADA`, `LOTE_TOGROUP_NO_ENCONTRADO` | No existe lo pedido. |
| 409 | `LOTE_TOGROUP_EN_CURSO`, `TOGROUP_COPILOT_OCUPADO`, `TOGROUP_REPUESTOS_RECOLECTOR_OCUPADO`, `CASO_CAMBIO_ENTRE_TANTO` | Ya hay otra operación en curso, o alguien cambió el dato mientras tanto: recargar y reintentar. |
| 422 | `FILTRO_PENDIENTE_DESCONOCIDO`, `TOGROUP_PLANTILLA_INVALIDA`, `TOGROUP_COPILOT_ADJUNTO_INVALIDO` | Datos de entrada inválidos. |
| 429 | `LIMITE_DE_TASA_EXCEDIDO` | Demasiadas peticiones seguidas: esperar los segundos que indica. |
| 503 | `WRITE_DISABLED`, `EXCEL_NO_ENCONTRADO`, `ERROR_LECTURA_EXCEL`, `HOJA_NO_ENCONTRADA`, `ENCABEZADOS_INCOMPATIBLES`, `FUENTE_ZK_AMBIGUA`, `COPILOT_SESION_NO_INICIADA`, `TOGROUP_PIPELINE_NO_CONFIGURADO` | Configuración o archivo productivo no disponible. `WRITE_DISABLED` = escritura apagada a propósito (§10.1). |
| 500 | (sin código) | Error no controlado: aparece en `backend.log` como "Error no controlado en <ruta> [referencia …]". |
| 502 / 504 | (no los genera el backend) | Vienen de Netlify o del Funnel. Confirmar con `tiempos_peticiones.log`. |

### 9.4 Avisos de la mascota

La mascota (robot de la pantalla) muestra **errores reales** de la API: cualquier status 0 ("Sin conexión con
el servidor") o ≥ 500, y los 4xx (salvo 401) de las acciones que no son consultas. No inventa errores. Si el
backend no tiene esos 5xx en `tiempos_peticiones.log`, el error vino de Netlify o del Funnel.

Si una pantalla dice «La mascota no guarda, envía ni borra nada: ese toque es tuyo» (423 `MASCOTA_NO_GUARDA`), fue
el candado de la mascota (docs/MASCOTA.md, fase 6): no es un error, la persona pulsa ese botón a mano.

---

## 10. Emergencias

### 10.1 Frenar toda escritura

Usarlo **solo** si se sospecha que la aplicación está dañando datos.

1. Editar `.env` y poner `WRITE_ENABLED=false`. Anotar el valor anterior (hoy `true`).
2. `DETENER_GTG.cmd` y luego `ARRANCAR_GTG.cmd`.
3. Todo se sigue viendo, pero los guardados responden "escritura deshabilitada" (503 `WRITE_DISABLED`) sin
   tocar los Excel. Avisar al responsable.
4. Para volver: `WRITE_ENABLED=true` y reiniciar igual.

### 10.2 Sospecha de acceso no autorizado

`DETENER_GTG.cmd` corta el acceso de inmediato (Funnel primero). Ver `docs/REMOTE_INCIDENT_RESPONSE.md`.

### 10.3 Guardado en estado incierto (conciliación)

- Lo provocan los errores marcados como "Conciliación" en §9.2 (por ejemplo, un corte de luz justo durante un
  guardado).
- El sistema bloquea los guardados nuevos y muestra el aviso en todas las pantallas.
- **TI no lo resuelve.** No se debe usar la pantalla de Conciliación, ni "forzar" ni "desbloquear". Lo resuelve
  el responsable, con reautenticación, un token de un solo uso y la palabra CONCILIAR.
- Los pasos de solo lectura están en `docs/RECONCILIATION_INCIDENT_RUNBOOK.md`.

### 10.4 Restaurar un respaldo

Hay un respaldo del XLSM anterior a cada guardado en `backups\`. **No restaurarlo a mano**: hay que cuidar la
cadena de versiones (hash de `operations.source_hash_after`). La restauración la hace el responsable.

---

## 11. Usuarios y accesos

**En la web: «Avanzado → Usuarios»** (`/usuarios`, solo ADMINISTRADOR): ver usuarios y su último ingreso, cambiar el
rol, activar o desactivar, y dar o quitar permisos. Reglas en `usuarios_service.py`, rutas `/api/admin/usuarios`:

- Cambiar el rol, activar y desactivar piden la contraseña de quien lo hace (`auth_service.reautenticar`; fallarla
  cuenta para el mismo bloqueo del login). Los permisos solo piden confirmar.
- Siempre queda al menos un administrador activo, aunque dos se quiten el rol a la vez (`BEGIN IMMEDIATE`).
- Nadie cambia su propio rol ni su acceso. JOLARTE (`history_db.ADMIN_USERNAME`) tampoco se cambia desde la web.
- Vale al instante: el rol y los permisos se leen en cada petición. Al cambiar el rol se actualiza también el rol
  guardado en sus avisos push; al desactivar se borran sus sesiones y avisos, y su lectura en Supabase.
- Cada cambio queda en `usuario_eventos` (quién, a quién, qué y cuándo), que la base no deja editar ni borrar. Los
  cambios hechos con los scripts de abajo **no** quedan ahí.
- Nunca muestra ni fija contraseñas. La mascota no lee esta pantalla ni pulsa sus botones.
- `AUTORIDAD_CASOS` e `INFORMES_OT` no se ofrecen: ya no hacen nada (se quitaron los casos).
- Límite: una suscripción push anterior al 2026-10-02 no guarda de quién es; esa sigue como de administrador.

Lo demás se hace en la PC servidora, desde la carpeta del proyecto (crear usuarios, contraseñas y emergencias).

| Tarea | Comando |
|---|---|
| Restablecer la contraseña de **cualquier** usuario | `CREAR_ADMINISTRADOR.cmd reset-password --username USUARIO` (pide la contraseña nueva oculta; mínimo 8 caracteres; entregarla en persona) |
| Ver el estado de un usuario | `CREAR_ADMINISTRADOR.cmd status --username USUARIO` |
| Desactivar / reactivar | `CREAR_ADMINISTRADOR.cmd deactivate --username USUARIO` / `activate` |
| Crear un administrador | `CREAR_ADMINISTRADOR.cmd create --username USUARIO` |
| Crear un usuario de otro rol | `backend\.venv\Scripts\python.exe backend\scripts\crear_usuario.py --help` |
| Otorgar permisos funcionales | `OTORGAR_PERMISOS_CASOS.cmd`, `OTORGAR_PERMISO_ALMACEN.cmd`, `OTORGAR_PERMISO_MASCOTA.cmd` (no hacen nada si el permiso ya está dado) |

- **Roles:**
  - `ADMINISTRADOR`: todo.
  - `CONTROL_CALIDAD`: Control Packing UL, Casos, Buscar, ficha en lectura, almacén y Ayuda.
  - `SOLICITANTE`: solo el almacén de repuestos.
- **Dispositivos:** con `DEVICE_APPROVAL_REQUIRED=false` (el valor por defecto), ingresar con la contraseña
  correcta aprueba el dispositivo solo. Se revocan en "Avanzado → Dispositivos". Detalle en
  `docs/DEVICE_AUTHORIZATION.md`.
- **Contraseña temporal:** el usuario solo puede entrar a "Cuenta y tema" hasta cambiarla.
- **Horario laboral:** con `HORARIO_LABORAL=12345=08:00-18:00;6=08:00-14:00` en `.env` (hora de Perú; 1=lunes …
  7=domingo; un día no listado no tiene acceso), fuera de horario nadie inicia sesión y las sesiones abiertas se cortan en la próxima acción, salvo
  `HORARIO_LIBRE_USUARIOS` (por defecto JOLARTE). Vacío = sin restricción. Cambiarlo exige reiniciar el backend.

---

## 12. Respaldos y datos

| Qué respaldar | Dónde | Cómo |
|---|---|---|
| Los dos Excel productivos | `C:\GTG_BIDATA_DATOS\` | Copia de archivos (mejor con el sistema detenido o con VSS) |
| Base auxiliar | `data\bd_mejorada_meta.sqlite3` | Copia **consistente**: backup de SQLite o snapshot VSS, nunca una copia en medio de una escritura |
| Configuración | `.env` | En un lugar protegido: tiene claves |
| Fotos y datos de la app | `data\` completo (~5,5 GB) | Si hay espacio |
| Respaldos del XLSM | `backups\` | Ya son respaldos; conviene copiarlos fuera de la PC |

- **Retención:** `BACKUP_RETENTION_COUNT=20` y `BACKUP_RETENTION_DAYS=90` solo **calculan** qué sobra. No hay
  borrado automático, así que `backups\` crece con cada guardado. Limpiarlo es una decisión del responsable.
- El despliegue (`ACTUALIZAR_DESDE_GITHUB.cmd`) también deja una copia de la base auxiliar en
  `%USERPROFILE%\respaldo_gtg`.
- El código está en GitHub (privado). El `.env`, `data\` y los Excel **no** están en GitHub.

---

## 13. Lo que TI nunca debe hacer

1. Abrir, editar, mover o renombrar el XLSM o el ZK de `C:\GTG_BIDATA_DATOS` con el sistema arriba (para
   consultarlos, usar una copia). No agregarles fórmulas.
2. Editar la base SQLite a mano, o borrar algo dentro de `data\`, `backups\` o `locks\`.
3. Usar Conciliación o "forzar/desbloquear" un guardado incierto.
4. Cambiar de rama, `git pull`, `git reset --hard`, `git clean`, o editar archivos en la carpeta del proyecto.
   Tiene que quedar en `master` y limpia. La única forma de actualizar es §14.
5. Ejecutar `npm run build`: equivale a desplegar.
6. Matar `python.exe` o `chrome.exe`, cerrar la ventana "GTG.BIDATA - remoto" o cerrar la sesión de Windows de
   CALIDAD.
7. Reiniciar la PC en horario de trabajo sin avisar.
8. Escribir contraseñas, captchas o códigos de verificación de otros servicios sin autorización del responsable.

---

## 14. Actualizaciones (despliegue)

```mermaid
flowchart LR
  A["Cambio en una rama"] --> B["Pull Request en GitHub"] --> C["Merge a master<br/>(responsable)"]
  C --> D["ACTUALIZAR_DESDE_GITHUB.cmd<br/>en la PC servidora (pide escribir SI)"]
  D --> E["git merge --ff-only<br/>+ rama respaldo-commit<br/>+ copia de la base auxiliar"]
  E --> F["Compila el frontend"]
  F -- "falla" --> R["Vuelve sola a la versión anterior"]
  F -- "ok" --> G["Reinicia el backend"] --> H["Verificar §6"]
```

- **Durante una ausencia del responsable, no se actualiza** salvo que él lo pida.
- Hacerlo fuera del horario de trabajo y después repetir la verificación de §6.
- Si algo falla tras un despliegue, primero se vuelve a la versión anterior (rama `respaldo-<commit>`) y
  después se diagnostica. Guía detallada: `docs/GUIA_ACTUALIZAR_PC.md`.
- Cada cambio deja una línea en `docs/BITACORA_CAMBIOS.md`.

---

## 15. Funciones del sistema

### 15.1 Pantallas

| Menú (grupo) | Ruta | Roles | Para qué |
|---|---|---|---|
| Dashboard | `/` | ADMIN | Resumen y pendientes del catálogo |
| Productos › Buscar productos | `/buscar` | ADMIN, CALIDAD | Buscar y abrir la ficha (`/ficha?modelo=`) |
| Productos › Lista / Editar en grilla / Agregar | `/productos`, `/productos-grilla`, `/agregar` | ADMIN | Editar fichas (`/productos/editar?modelo=`) y dar altas |
| Productos › Historial | `/historial` | ADMIN | Operaciones de guardado y su detalle |
| Productos › Fichas TOGroup | `/administracion/fichas-togroup` | ADMIN | Lotes de scraping TOGroup + Copilot |
| Control de calidad › Control Packing UL | `/fotos-fuentes` | ADMIN, CALIDAD | Fotos de manual, especificaciones y producto por packing; informes |
| Control de calidad › Casos | `/fotos-fuentes/casos` | ADMIN, CALIDAD | Casos nacidos de observaciones |
| Repuestos › Almacén / Solicitudes / Kardex e I/O | `/almacen…` | los 3 roles | Stock, pedidos y movimientos de repuestos |
| Avanzado › Modo híbrido, Actualizar DATA, Importar ZK, Conciliación, Migración CJ/CK/CL, Usuarios, Dispositivos, Estado técnico | `/hibrido`, `/administracion/...`, `/usuarios`, `/dispositivos`, `/estado` | ADMIN | Herramientas administrativas |
| Cuenta y tema | `/cuenta/contrasena` | los 3 roles | Contraseña y apariencia |
| Ayuda | `/ayuda` | ADMIN, CALIDAD | Ayuda para el usuario |

Las fuentes son `frontend/src/app/router.tsx` (rutas) y `components/layout/navItems.ts` (menú). Una ruta sin
`roles` explícitos es solo para ADMINISTRADOR. La barrera real la pone siempre el backend.

### 15.2 Permisos funcionales (además del rol)

| Permiso | Quién lo tiene | Qué permite |
|---|---|---|
| `AUTORIDAD_CASOS` | EVENTURA | Decisión final de los casos |
| `INFORMES_OT` | JSERNA | Informes y OT |
| `ALMACEN_REPUESTOS` | JSERNA | Encargado del almacén |
| `MASCOTA` | Todos los usuarios activos (`OTORGAR_PERMISO_MASCOTA.cmd`; uno nuevo: volver a correrlo) | Ver la mascota y su chat «Escríbeme» (reglas y, con `MASCOTA_GEMINI_API_KEY`, Gemini; con el poder del rol, nunca guarda) |
| `MASCOTA_ARCHIVOS` | JOLARTE | La mascota con Gemini lee y busca en el código y los docs (solo lectura; nunca datos, `.env` ni logs) |

JOLARTE es administrador, pero **no** tiene la autoridad final de los casos.

### 15.3 API (backend, prefijo → candado)

- **Sin candado / público:**
  - `/api/auth`: login, logout, me, change-password;
  - `GET /api/health/live|ready`.
- **Token propio:** `/api/lectura/productos`, para el Excel de diseño con `Bearer LECTURA_DISENO_TOKEN`. Sin token configurado responde 404.
- **Calidad o administrador:** `/api/products`, `/api/fotos-fuentes`, `/api/casos` (SSE `/stream`).
- **Los tres roles:** `/api/almacen` (las acciones exigen `ALMACEN_REPUESTOS`) y `/api/notifications`.
- **Administrador:**
  - productos y guardado: `/api/dashboard`, `/api/audit`, `/api/save`, `/api/history`, `/api/drafts`, `/api/exports`;
  - herramientas: `/api/actualizar-data`, `/api/admin/zk`, `/api/admin/reconciliation`, `/api/admin/global-migration`;
  - TOGroup y Copilot: `/api/admin/togroup-pipeline`, `/api/admin/copilot`;
  - estado y metadatos: `/api/status`, `/api/metadata`, `GET /api/health`.
- **Dispositivo principal:** las acciones de `/api/devices`.

---

## 16. Flujos internos

### 16.1 Guardado seguro (cómo se escribe el Excel sin perder datos)

```mermaid
flowchart TD
  A["Usuario edita"] --> B["Auditoría (preview inmutable)<br/>/api/audit/preview-*"]
  B --> C["Comprobar disponibilidad<br/>/api/save/check-availability"]
  C --> D["Preparar + ensayo sobre copia aislada<br/>/api/save/prepare · dry-run"]
  D --> E["Guardado real /api/save/commit"]
  E --> E1{"¿WRITE_ENABLED y ALLOW_ORIGINAL_REPLACEMENT?"}
  E1 -- No --> X["503 WRITE_DISABLED (no toca nada)"]
  E1 -- Sí --> F["Revalidar → integridad → candado → RESPALDO → temporal<br/>→ escritura quirúrgica XML → verificación"]
  F --> G["Reemplazo atómico del XLSM"]
  G --> H["Historial (operations, hash antes/después)"]
  F -- "falla antes de reemplazar" --> Y["Error recuperable: el Excel NO cambió"]
  G -- "no se puede confirmar" --> Z["Rollback desde el respaldo.<br/>Si tampoco se confirma: CONCILIACIÓN (bloquea guardados)"]
```

- El destino es siempre el `EXCEL_PATH` del `.env`, nunca lo que mande el navegador (`production_path_guard`).
- Las columnas calculadas CJ, CK y CL salen solo de `avance_service`, `vigente_service` y `ft_web_service`. La
  columna CI (N ORDEN) no se toca nunca.
- El estado real se verifica por hash: el SHA-256 del XLSM tiene que coincidir con `operations.source_hash_after`
  de la última operación con `replacement_performed=1`.

### 16.2 Fichas TOGroup + Copilot

1. **Lote:** `RESOLVIENDO` → `SCRAPEANDO` (bot TOGroup: texto, medidas, manual, fotos) → `ESPERANDO_COPILOT`.
2. **Copilot:** Chrome con perfil propio, cola y candado interproceso. La respuesta se normaliza y se
   interpreta en dos formas:
   - una **pregunta de auditoría**;
   - una **ficha** con seis secciones (ESPECIFICACIONES, APLICACION, RECOMENDACION, OBSERVACION, ACCESORIOS,
     EMPAQUE), más DESCRIPCION opcional, que genera una solicitud de cambio de descripción para WhatsApp.
3. **Repuestos `-SP-`:** el **recolector** lee AMS y togroup con su propio Chrome e inicia sesión solo.
   - AMS: cierra el aviso "Change Password" con Cancel, nunca lo cambia.
   - togroup: en un dispositivo nuevo pide captcha y código por correo, y eso lo hace una persona.
4. De `LISTO` a producción siempre hay un **clic humano** ("Guardado real").

### 16.3 Control Packing UL, casos y almacén

- **Control Packing UL** (`foto_fuentes_service`):
  - modos `PACKING` / `INDEPENDIENTE`;
  - fotos `MAN`, `ESPEC`, `ALLI`, más observaciones y video;
  - veredicto `CONFORME` / `OBSERVACION`;
  - informes con las fotos a tamaño original.
- **Casos:**
  - nacen de una observación;
  - estados de `REPORTADO` a `CERRADO`, con movimientos entre sedes, informe y visto bueno;
  - tiempo real por SSE.
- **Almacén:**
  - todo en la base auxiliar;
  - el stock es la suma del kardex (protegido por triggers);
  - solicitudes `ENVIADA → APROBADA/RECHAZADA → ENTREGADA` (o `CANCELADA`).

---

## 17. Riesgos conocidos y mejoras recomendadas

| Riesgo (verificado el 2026-11-06) | Impacto | Recomendación |
|---|---|---|
| **No hay arranque sin intervención:** `AutoAdminLogon=0`; el sistema depende de que alguien inicie sesión | Tras un corte o un reinicio nocturno, cae hasta que llega alguien | Mudar a un servidor (§18), o decidir inicio automático de sesión / servicio de Windows (decisión del responsable y de TI: tiene implicaciones de seguridad) |
| La BIOS puede no encender la PC sola tras un corte | Lo mismo | TI: revisar la opción "Restore on AC power loss" y considerar un UPS |
| El backend vive en una ventana de consola de la sesión del usuario | Cerrar la ventana o la sesión lo apaga | Correrlo como servicio en el servidor definitivo |
| Un relay del Funnel falló de forma intermitente | Errores a ratos en los celulares | `INSPECTOR_CONEXION.cmd` para tener registro; si se repite, reportarlo a Tailscale |
| **Logs perdidos:** los módulos que usan `logging.getLogger(__name__)` (por ejemplo el recolector de repuestos y el pipeline TOGroup) no escriben en `backend.log` | Sus fallas no dejan rastro | Corregir en código (pendiente) |
| `backups\` no se limpia solo | Crece el disco (hoy 317 MB, ~296 GB libres) | Política de limpieza decidida por el responsable |
| PC con 7,8 GB de RAM y varios Chrome de Selenium | Con poca memoria libre, las automatizaciones se vuelven lentas o se cortan | Cerrar Chrome que no se usen; servidor con más RAM |
| Las imágenes de productos están en el OneDrive personal del responsable | Si se desincroniza, faltan imágenes | Moverlas a una carpeta de la empresa (§18) |
| `CLAUDE.md` §3 todavía describe los Excel en la carpeta de red | Confunde a quien lo lea | Los datos están en `C:\GTG_BIDATA_DATOS` (`MOVER_DATOS_A_LOCAL.cmd`); manda el `.env` |

---

## 18. Migración a un servidor de la empresa

**Objetivo:** que GTG.BIDATA corra en un equipo que no se apague. Hoy corre en una PC que se apaga, y por eso
cada mañana el acceso desde los celulares tarda en volver.

### 18.1 Requisitos

| Requisito | Por qué |
|---|---|
| **Windows** (Server 2019+ o Windows 10/11 Pro) | Scripts `.cmd`, candados de archivo de Windows, Chrome/Selenium. **No necesita Excel instalado.** |
| Python 3.10, Node.js 24, Git, Google Chrome | Las mismas versiones que el equipo actual |
| ≥ 8 GB de RAM (mejor 16), ≥ 30 GB libres | ~6 GB de datos hoy, más crecimiento |
| Sin suspensión; reinicios de Windows Update programados y conocidos | Tras cada reinicio hay que arrancar (o tener arranque automático) |
| Un usuario de Windows fijo, con la sesión siempre iniciada | Chrome de Copilot y del recolector usan perfiles con sesión |
| Acceso a `\\192.168.2.30\Productos SAFARI - Informacion` | BIGDATA y la copia para diseño |
| Salida 443 a GitHub, Supabase, Netlify, Microsoft Copilot, Anthropic, Tailscale, togroup y AMS | No necesita puertos de entrada |
| Permiso para Tailscale (o una URL HTTPS equivalente de TI) | Acceso desde los celulares |

**Decisiones del responsable antes de mudar:**
- imágenes de productos (OneDrive o carpeta de red);
- cuentas de Copilot, togroup y AMS en el servidor;
- cuenta de Tailscale;
- fecha del corte.

### 18.2 Pasos

**Preparación (sin cortar nada):**
1. Instalar Python 3.10, Node 24, Git, Chrome y Tailscale, y desactivar la suspensión.
2. `git clone` del repositorio privado (rama `master`).
3. Crear el entorno de Python (`python -m venv backend\.venv` y luego
   `backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt`), y después `cd frontend` y
   `npm ci`.
4. Copiar las herramientas externas (`TOTAL_JADEVER_UI` con su entorno, `GENERADOR_PAQUETES_FICHAS`). Los
   entornos de Python suelen tener que recrearse.
5. Crear el `.env` del servidor cambiando **todas** las rutas (`EXCEL_PATH`, `ZK_PATH`, `PRODUCTION_ROOT`,
   `PRODUCTION_ZK_PATH`, `TEMP_DIR`, `BACKUP_DIR`, `LOG_DIR`, `LOCK_DIR`, `DATA_DIR`, `META_DB_PATH`,
   `PRODUCT_IMAGES_*`, `TOGROUP_*`, `GENERADOR_PAQUETES_DIR`, `COPILOT_CHROME_PROFILE_DIR`,
   `REPUESTOS_CHROME_PROFILE_DIR`). `TEMP_DIR` tiene que estar en el mismo disco que los Excel.
6. Ensayo con **copias** y `WRITE_ENABLED=false`.
7. Unir el servidor a Tailscale y anotar su nombre `.ts.net`.

**Corte (fuera de horario, con autorización del responsable):**
8. `DETENER_GTG.cmd` en la PC vieja.
9. Copiar al servidor:
   - los Excel, `data\`, `backups\` y el `.env` adaptado;
   - los perfiles de Chrome conviene recrearlos iniciando sesión de nuevo.

   Comparar los hashes antes y después (`certutil -hashfile ARCHIVO SHA256`).
10. Restaurar `WRITE_ENABLED=true` y ejecutar `ARRANCAR_GTG.cmd` en el servidor.
11. Cambiar la URL pública en `netlify.toml` (PR + redespliegue de Netlify), en la prueba de §6 y en los
    documentos que mencionan `desktop-qsrknno`.
12. Iniciar sesión en Copilot, togroup y AMS en los Chrome del servidor.
13. Verificar:
    - la prueba de §6 con el nombre nuevo;
    - un ingreso desde un celular con datos móviles;
    - un guardado real chico, comprobando que el hash del XLSM cambie y quede en el historial.

**Vuelta atrás:** detener el servidor, devolver `netlify.toml` al nombre anterior y arrancar la PC vieja. Si se
guardó algo en el servidor, primero copiar de vuelta los Excel y la base, comparando hashes.

**Después:** decidir el arranque automático (tarea programada "al iniciar el sistema" o servicio), actualizar
§3 de este manual con las rutas nuevas y dejar la PC vieja apagada como respaldo unas semanas.

---

## Anexo A — Para una sesión de Claude

- **Antes de cualquier tarea:**
  - leer `docs/REGLAS_ANTES_DE_CADA_PROMPT.md` y `CLAUDE.md` §1;
  - reconstruir el estado con `git status` / `git log`;
  - nunca asumir el estado por lo escrito en un documento.
- **La carpeta `Documents\BD_MEJORADA` es producción:**
  - trabajar en un `git worktree` aparte, con su rama y su PR, y desplegar con `ACTUALIZAR_DESDE_GITHUB.cmd` (lo corre Jhordy);
  - no reiniciar sin autorización;
  - git, desde Bash: en PowerShell da "Acceso denegado".
- **Explorar el código:**
  1. graphify **primero** (`C:\Users\Intel\Documents\GTG_GRAPHIFY`). Si `HEAD` ≠ `origin/master`: `git pull --ff-only && GRAPHIFY_BACKEND=none ~/.local/bin/graphify update .`
  2. Luego `graphify query "<pregunta>" --budget 1200`.
  3. Recién después, grep puntual.
- **Verificar cambios:**
  - backend: `pytest` del área (los tests exigen `EXCEL_PATH`/`ZK_PATH` existentes; en un worktree, pasar archivos vacíos de mentira);
  - frontend: `npm run typecheck`, `npm run lint` y `npm test`;
  - nunca `npm run build`;
  - subagentes `verificador`, `revisor` y `auditor-hash`.
- **No escribir nunca:**
  - credenciales de personas, captchas ni códigos de verificación;
  - en el XLSM o el ZK fuera del pipeline de guardado;
  - SQLite a mano.
- **Docstrings desactualizados:** la cabecera de `safe_save_service.py` dice que `commit()` no existe. Manda `api/routes/save.py`.
- **Trampas verificadas:** falso OK del Funnel desde la propia PC; "error 500" de la mascota sin 5xx en el backend; logs de `__name__` fuera de `backend.log`; aviso de AMS; verificación de dispositivo de togroup; poca RAM con varios Chrome.

## Anexo B — Referencias

- **Reglas e historia:**
  - `docs/REGLAS_ANTES_DE_CADA_PROMPT.md` (reglas nacidas de caídas reales);
  - `docs/HISTORIAL_TECNICO_2026.md` y `docs/BITACORA_CAMBIOS.md`.
- **Operación remota e incidentes:**
  - `docs/TAILSCALE_FUNNEL_OPERATIONS.md`;
  - `docs/REMOTE_INCIDENT_RESPONSE.md`;
  - `docs/RECONCILIATION_INCIDENT_RUNBOOK.md`.
- **Guardado y errores:**
  - `docs/SAFE_SAVE_PIPELINE.md`;
  - `docs/SMART_ERROR_HANDLING.md`.
- **Despliegue y accesos:**
  - `docs/GUIA_ACTUALIZAR_PC.md`;
  - `docs/DEVICE_AUTHORIZATION.md`;
  - `docs/PLAN_BUZON_SUPABASE.md`.
- **Mapa de todos los documentos:** `docs/INDEX.md`.
