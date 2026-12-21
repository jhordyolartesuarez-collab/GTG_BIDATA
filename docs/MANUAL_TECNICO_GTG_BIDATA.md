# GTG.BIDATA — Manual técnico del sistema

**Para:** el equipo de TI, y para cualquier persona o sesión de Claude que tenga que operar el sistema sin el
responsable. **Responsable:** Jhordy Olarte (usuario JOLARTE). **Versión:** 2026-12-02, verificado contra el
equipo real (`DESKTOP-QSRKNNO`) y el código de `master` (`ecc15b0`). Reemplaza a `GUIA_SOPORTE_TI.md` (PR #87)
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
| ¿Cómo entran los usuarios? | En la oficina: `http://127.0.0.1:8000` desde esa PC. Desde fuera y desde el celular: `https://app.gtgbidata.org` (Cloudflare, docs/ENTRADA_CLOUDFLARE.md). `https://gtg-bidata.netlify.app` queda de respaldo mientras pasa el equipo. El Tailscale Funnel ya no se usa. |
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
    NET["Cloudflare<br/>app.gtgbidata.org<br/>(la página)"]
    CF["Cloudflare Tunnel<br/>app.gtgbidata.org/api<br/>(y api.gtgbidata.org)"]
    SUP["Supabase<br/>(espejo de lectura + buzón)"]
    GH["GitHub privado<br/>GTG_BIDATA (código)"]
    EXT["togroup.com · AMS · Copilot · Gemini<br/>(fuentes de fichas)"]
  end
  subgraph Servidor["PC servidora DESKTOP-QSRKNNO · usuario CALIDAD"]
    TS["Servicio cloudflared<br/>(arranca solo con Windows)"]
    BE["Backend FastAPI/uvicorn<br/>127.0.0.1:8000<br/>(ventana minimizada 'GTG.BIDATA - remoto')<br/>sirve también la página compilada"]
    DB[("Base auxiliar SQLite<br/>data\bd_mejorada_meta.sqlite3")]
    XL[("XLSM productivo + ZK<br/>C:\GTG_BIDATA_DATOS")]
    FILES[("data: fotos, importaciones<br/>backups · logs")]
    CH["Chrome de Selenium<br/>Copilot · recolector · bot TOGroup"]
  end
  SMB[("Carpeta de red<br/>\\192.168.2.30\Productos SAFARI")]
  OD[("OneDrive de Jhordy<br/>imágenes de productos")]
  GAR["Garantías (PHP de la red interna)<br/>OT, TK y PR"]

  CEL --> NET --> CF
  CF --> TS --> BE
  PC --> BE
  BE --> DB
  BE --> XL
  BE --> FILES
  BE -. "reflejo, nunca bloquea" .-> SUP
  NET -. "si la PC no responde: solo lectura" .-> SUP
  BE --> CH --> EXT
  BE --> SMB
  BE --> OD
  BE --> GAR
  GH -. "ACTUALIZAR_DESDE_GITHUB.cmd" .-> BE
```

| Pieza | Tecnología / versión | Notas |
|---|---|---|
| Backend | Python 3.10.11, FastAPI + uvicorn | Escucha **solo** en `127.0.0.1:8000`; nunca abre puertos de red. Sirve también la página compilada (`frontend\dist`). |
| Frontend | React + Vite + AG Grid, Node v24.13.1 | Se compila en el despliegue. `npm run build` **equivale a desplegar**. |
| Fuente de verdad | XLSM con macros (hoja `BD_PRODUCTOS`) + `ZK_ORDENAMIENTO.xlsx` | Solo los escribe el proceso de guardado seguro (§16.1). |
| Base auxiliar | SQLite | Usuarios, sesiones, historial de operaciones, borradores, lotes TOGroup, OT de packing, almacén y colas. |
| Acceso remoto | Cloudflare Tunnel (`cloudflared`, servicio de Windows con inicio automático) | `app.gtgbidata.org/api/*` y `api.gtgbidata.org` → `127.0.0.1:8000`. Reemplazó al Funnel el 2026-11-07. `TAILSCALE_FUNNEL=false` en `.env`. |
| Pantallas en Cloudflare | `wrangler.jsonc` | Entrega la página en `app.gtgbidata.org`. Publica sola cada fusión a `master`. |
| Netlify (respaldo) | `netlify.toml` | La entrada anterior: sirve la página y reenvía `/api/*` a `api.gtgbidata.org`. Cada despliegue gasta créditos. Corta las peticiones a los ~26 s. |
| Supabase | `SUPABASE_URL` en `.env` | Espejo de lectura y buzón de Operaciones: con `SUPABASE_OPERACIONES=true` la PC copia sus pantallas y recoge cada 20 s lo que registraron con la PC apagada (docs/OPERACIONES.md, «Sin PC»). Un guardado **nunca** depende de Supabase. |
| Garantías | PHP de la red interna (`GARANTIAS_URL`) | GTG crea OT y lee TK/OT/PR con el usuario de Garantías de cada persona (docs/OT_GARANTIAS.md). |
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
| Respaldos del XLSM (uno antes de cada guardado) | `...\BD_MEJORADA\backups` (143 archivos y ~366 MB el 2026-12-02) |
| Base auxiliar | `...\BD_MEJORADA\data\bd_mejorada_meta.sqlite3` |
| Fotos, importaciones y perfiles de Chrome | `...\BD_MEJORADA\data\` (~6,9 GB el 2026-12-02) |
| Logs | `...\BD_MEJORADA\logs\` |
| Candados de guardado | `...\BD_MEJORADA\locks\` |
| Imágenes de productos | OneDrive de Jhordy (`PRODUCT_IMAGES_SAFARI_DIR`, `PRODUCT_IMAGES_AUTOPARTES_DIR`) |
| Herramientas TOGroup | `Documents\TOTAL_JADEVER_UI` (bot + `config.json`) y `Desktop\GENERADOR_PAQUETES_FICHAS` |
| Carpeta de red (BIGDATA, copia para diseño) | `\\192.168.2.30\Productos SAFARI - Informacion` |
| Archivo **legado** (lo usa el equipo a mano; GTG nunca lo escribe) | `\\192.168.2.30\...\Información de datos técnicos.xlsm` (`LEGACY_EXCEL_PATH`) |
| Configuración | `.env` en la raíz del proyecto. **Contiene claves: no copiarlo, no enviarlo, no subirlo.** |
| Disco | C: con ~259 GB libres de 465 GB (2026-12-02) |

---

## 4. Qué pasa si se apaga

```mermaid
flowchart TD
  A["Corte de luz / reinicio de Windows / apagado"] --> B{"¿La PC vuelve a encender sola?"}
  B -- "No (depende de la BIOS: 'restore on AC power loss')" --> X["Sistema caído hasta que alguien la encienda"]
  B -- Sí --> C["Windows queda en la pantalla de inicio de sesión<br/>(AutoAdminLogon=0)"]
  C --> D{"¿Alguien inicia sesión como CALIDAD?"}
  D -- No --> X2["Sistema caído.<br/>cloudflared sí arranca (servicio), pero no hay backend"]
  D -- Sí --> E["Inicio de Windows ejecuta GTG.BIDATA.lnk → ARRANCAR_GTG.cmd"]
  E --> F{"¿Hay internet y cloudflared está corriendo?"}
  F -- Sí --> G["LOCAL + REMOTO en ~1 min"]
  F -- No --> H["Solo LOCAL: se entra en la PC servidora, los celulares no"]
```

| Situación | Qué ve el usuario | ¿Se pierden datos? | Cómo vuelve |
|---|---|---|---|
| **Corte de luz o apagado** | Nadie entra: ni la oficina ni los celulares. Cloudflare (o Netlify) puede mostrar la app **sin PC** (Supabase): consultar productos y, solo Operaciones, registrar descargas que la PC guarda al encender. | No. Si justo había un guardado en curso, queda para conciliación (§10.3). | Encender la PC, iniciar sesión como CALIDAD y verificar (§5, §6). |
| **Reinicio por Windows Update** | Igual que un corte. | No. | Igual: alguien tiene que iniciar sesión. Conviene programar los reinicios fuera de horario. |
| **Cerrar la sesión de Windows** (o "cambiar de usuario" y cerrarla) | Se cae todo: el backend vive en la sesión de CALIDAD. | No. | Volver a iniciar sesión (se arranca solo) o ejecutar `ARRANCAR_GTG.cmd`. |
| **Cerrar la ventana minimizada "GTG.BIDATA - remoto"** | Se cae todo: esa ventana **es** el backend. | No. | `ARRANCAR_GTG.cmd`. |
| **Bloquear la pantalla** (Win+L) | Nada: sigue funcionando. | — | — |
| **Suspensión o hibernación** | Se cae mientras duerme. Hoy están en "nunca". | No. | Despertar la PC; si los celulares no entran, ver §8. |
| **Internet caído en la oficina** | La oficina sigue entrando por `127.0.0.1`; los celulares no. Copilot, TOGroup y Supabase se detienen. | No. | Vuelve solo cuando vuelve internet; verificar (§6). |
| **Cloudflare Tunnel caído** (servicio `cloudflared` detenido o Cloudflare con problemas) | La PC servidora entra; los celulares no. | No. | §8. Si el servicio está detenido, TI lo inicia desde `services.msc`. |
| **Netlify caído** | `gtg-bidata.netlify.app` no carga. | No. | Entrar por `https://app.gtgbidata.org`. |
| **Supabase caído** | Nada visible: el espejo se pone al día después. Con la PC también apagada, no hay modo sin PC. | No. | Solo. |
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
5. Verificar (§6). El servicio `cloudflared` arranca solo con Windows: los celulares vuelven a entrar cuando el
   backend responde. La espera de ~30 minutos era del Funnel, que ya no se usa.

### 5.2 Qué hace `ARRANCAR_GTG.cmd` por dentro

```mermaid
flowchart TD
  S["ARRANCAR_GTG.cmd"] --> P{"¿Puerto 8000 ya escuchando?"}
  P -- Sí --> OK["'YA estaba en ejecución' — no relanza"]
  P -- No --> R["INICIAR_GTG_BIDATA_REMOTO.cmd"]
  R --> C1{"¿Existen backend\.venv, frontend\dist y .env?"}
  C1 -- No --> E1["ERROR y sale (código 1)"]
  C1 -- "Sí (con TAILSCALE_FUNNEL=false no exige Tailscale)" --> U["Arranca uvicorn en una ventana minimizada<br/>'GTG.BIDATA - remoto' (log: logs\backend_remote_v2.log)"]
  U --> H{"¿/api/health/live = 200?"}
  H -- No --> E2["ERROR: detiene lo que inició y sale"]
  H -- Sí --> F["Se asegura de que el Funnel quede apagado"]
  F --> V["Prueba app.gtgbidata.org (Cloudflare) → 'Verificación remota: OK'<br/>(o ADVERTENCIA si no responde)"]
```

### 5.3 Otros scripts de operación (en la carpeta del proyecto, doble clic)

| Script | Para qué | ¿Cambia algo? |
|---|---|---|
| `ARRANCAR_GTG.cmd` | Encender (local + remoto, con caída a solo local) | Sí, arranca |
| `DETENER_GTG.cmd` | Apagar el backend: corta a todos, oficina y celulares. `cloudflared` sigue corriendo, sin nada que servir. No toca los Excel. | Sí, detiene |
| `GTG.cmd` | Menú con todo: iniciar, estado, detener, remoto, fuentes | Según la opción |
| `ESTADO_GTG_BIDATA_REMOTO.cmd` | Estado: backend, salud, entrada pública, escritura habilitada, candados. Que el Funnel salga apagado es lo normal. | No (solo lee) |
| `DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd` | Diagnóstico de Tailscale (solo sirve si se vuelve al Funnel) | No (solo lee) |
| `INSPECTOR_CONEXION.cmd` | Monitor permanente: backend, Netlify, Cloudflare, Supabase y la salida a internet cada 30 s, con pitido al caer o volver | No (solo lee) |
| `MEDIR_RENDIMIENTO_GTG.cmd` | Mediciones de rendimiento | No (solo lee) |
| `ACTUALIZAR_DESDE_GITHUB.cmd` | Desplegar una versión nueva (§14) | Sí: reinicia |

La tarea programada `\ARRANCAR_GTG` existe, pero es "Solo a petición": **no** se dispara sola.

---

## 6. Cómo comprobar que funciona

Se comprueba siempre **por el camino real del usuario**: `app.gtgbidata.org` → Cloudflare Tunnel → PC.

1. **Local:** en la PC servidora, abrir `http://127.0.0.1:8000/api/health/live`. Tiene que responder
   `"vivo": true`. `http://127.0.0.1:8000/api/health/ready` dice además:
   - `listo`: los dos Excel están accesibles;
   - `escritura_habilitada`;
   - `cache_activa`.

   Si `listo` es `false`, el backend está arriba pero no encuentra el XLSM o el ZK: revisar
   `C:\GTG_BIDATA_DATOS`.
2. **Pública, tramo por tramo** (Git Bash en la PC servidora):

   ```bash
   # Cloudflare -> PC (tiene que dar 200)
   curl -s -o /dev/null -w "cloudflare %{http_code}\n" -m 30 https://api.gtgbidata.org/api/health/live
   # Camino completo del usuario: tiene que devolver el JSON de salud, no una página HTML
   curl -s -m 30 https://app.gtgbidata.org/api/health/live
   # El servicio del túnel (tiene que decir RUNNING)
   sc query cloudflared
   ```
   - Los dos responden bien: la entrada pública funciona.
   - Solo falla `app`: revisar las rutas en el panel de Cloudflare (docs/ENTRADA_CLOUDFLARE.md).
   - Los dos fallan y `http://127.0.0.1:8000` responde: es el túnel o internet.
   - `app` devuelve HTML: falta la ruta `app.gtgbidata.org/api/*` sin Worker.
3. **Monitor permanente:** `INSPECTOR_CONEXION.cmd` prueba cada tramo (más Supabase y la salida a internet) cada
   30 s, y anota cada caída y cada vuelta en `logs\inspector_conexion.log`.
4. **Prueba humana:** pedirle a alguien que entre desde su celular **con datos móviles**, no por el wifi de la
   oficina.

---

## 7. Cómo detenerlo y reiniciarlo bien

- **Detener:** `DETENER_GTG.cmd`. Apaga el backend. No toca los Excel. El servicio `cloudflared` no se detiene ni hace falta.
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
  A -- Sí --> C{"¿Falla también en la PC servidora, o solo desde fuera?"}
  C -- "También en la PC" --> D["Problema de la aplicación:<br/>ver el error exacto en pantalla y el catálogo (§9)"]
  C -- "Solo desde fuera" --> E{"Prueba tramo por tramo (§6.2)"}
  E -- "Cloudflare falla" --> F{"sc query cloudflared:<br/>¿RUNNING?"}
  F -- No --> F1["TI: iniciar el servicio cloudflared en services.msc"]
  F -- Sí --> F2["¿Hay internet en la PC?<br/>Si hay, dejar INSPECTOR_CONEXION.cmd registrando y avisar al responsable"]
  E -- "Solo falla Netlify" --> G["Es Netlify: esperar.<br/>504 a los ~26 s = operación pesada"]
  E -- "Los dos 200" --> G2["Pedir captura del error y revisar el catálogo (§9)"]
```

### Síntomas frecuentes

| Síntoma | Causa habitual | Qué hacer |
|---|---|---|
| Nadie entra, ni desde la PC | Backend detenido (corte, reinicio, sesión cerrada, ventana cerrada) | `ESTADO_GTG_BIDATA_REMOTO.cmd`; si dice INACTIVO, `ARRANCAR_GTG.cmd`. |
| La PC servidora entra; los celulares no | `cloudflared` detenido, sin internet, o Netlify/Cloudflare con problemas | Prueba §6.2 para saber qué tramo falla. |
| Celulares con fallas a ratos; la mascota dice "error 500" | Corte corto de red, si el backend no registró ningún 5xx | `tiempos_peticiones.log` (¿hay 5xx a esa hora?) y `INSPECTOR_CONEXION.cmd`. |
| Error 504 al abrir algo pesado | Netlify corta a los ~26 s | Normal en informes o lotes grandes: la app reintenta. Si pasa con todo, el backend está lento o caído. |
| "El archivo está abierto" al guardar | Alguien abrió el XLSM o el ZK en Excel | Encontrar quién y pedir que lo cierre. **No** matar Excel en la PC. Reintentar. |
| Aviso de **conciliación pendiente** / guardados bloqueados | Un guardado quedó en estado incierto | **No hacer nada en el sistema.** Se puede seguir consultando. Avisar al responsable (§10.3). |
| "database is locked" | Una operación larga en curso | Esperar 1–2 min. Si se repite durante más de 15 min, revisar `logs\backend.log`. |
| Fichas TOGroup o Copilot trabado / "pide iniciar sesión" | Chrome de Copilot o del recolector sin sesión; togroup pide verificar el dispositivo | No es urgente: el resto funciona. Iniciar sesión en esa ventana de Chrome con la cuenta que indique el responsable (captcha y código por correo: lo hace una persona). |
| Disco casi lleno | Fotos y respaldos (no se borran solos). Con menos de 5 GB libres, los chats no aceptan fotos ni archivos | Avisar. No borrar `data\` ni `backups\`. |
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
| `funnel_state_previo.txt` | Histórico del Funnel (ya no se usa). |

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

### 9.3 Errores generales de la API (`core/exceptions.py`, 57 códigos)

| HTTP | Códigos más comunes | Significado |
|---|---|---|
| 401 | `NO_AUTENTICADO`, `SESION_EXPIRADA`, `CREDENCIALES_INVALIDAS`, `CUENTA_BLOQUEADA`, `FUERA_DE_HORARIO` | Hay que volver a iniciar sesión. `FUERA_DE_HORARIO` = fuera del horario laboral (§11). `CUENTA_BLOQUEADA` = demasiados intentos fallidos (bloqueo temporal). |
| 403 | `ACCESO_DENEGADO`, `DISPOSITIVO_NO_AUTORIZADO`, `CAMBIO_DE_CONTRASENA_REQUERIDO`, `DRY_RUN_NO_DISPONIBLE` | El rol no alcanza; el dispositivo no está aprobado; o tiene contraseña temporal y debe cambiarla. |
| 404 | `PRODUCTO_NO_ENCONTRADO`, `PREVIEW_NO_ENCONTRADO`, `IMAGEN_NO_ENCONTRADA`, `LOTE_TOGROUP_NO_ENCONTRADO` | No existe lo pedido. |
| 409 | `LOTE_TOGROUP_EN_CURSO`, `TOGROUP_COPILOT_OCUPADO`, `TOGROUP_REPUESTOS_RECOLECTOR_OCUPADO` | Ya hay otra operación en curso, o alguien cambió el dato mientras tanto: recargar y reintentar. |
| 422 | `FILTRO_PENDIENTE_DESCONOCIDO`, `TOGROUP_PLANTILLA_INVALIDA`, `TOGROUP_COPILOT_ADJUNTO_INVALIDO` | Datos de entrada inválidos. |
| 429 | `LIMITE_DE_TASA_EXCEDIDO` | Demasiadas peticiones seguidas: esperar los segundos que indica. |
| 503 | `WRITE_DISABLED`, `EXCEL_NO_ENCONTRADO`, `ERROR_LECTURA_EXCEL`, `HOJA_NO_ENCONTRADA`, `ENCABEZADOS_INCOMPATIBLES`, `FUENTE_ZK_AMBIGUA`, `COPILOT_SESION_NO_INICIADA`, `TOGROUP_PIPELINE_NO_CONFIGURADO` | Configuración o archivo productivo no disponible. `WRITE_DISABLED` = escritura apagada a propósito (§10.1). |
| 500 | (sin código) | Error no controlado: aparece en `backend.log` como "Error no controlado en <ruta> [referencia …]". |
| 502 / 504 | (no los genera el backend) | Vienen de Netlify o de Cloudflare. Confirmar con `tiempos_peticiones.log`. |

### 9.4 Avisos de la mascota

La mascota (robot de la pantalla) muestra **errores reales** de la API: cualquier status 0 ("Sin conexión con
el servidor") o ≥ 500, y los 4xx (salvo 401) de las acciones que no son consultas. No inventa errores. Si el
backend no tiene esos 5xx en `tiempos_peticiones.log`, el error vino de Netlify o de Cloudflare.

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

`DETENER_GTG.cmd` corta el acceso de inmediato: apaga el backend y nadie entra, ni de la oficina ni de fuera. Ver `docs/REMOTE_INCIDENT_RESPONSE.md`.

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

- **En línea / Offline** (2026-12-12): en línea = una sesión suya pidió algo en los últimos 3 minutos (`EN_LINEA`, sale de
  `sessions.last_access_at`). Con la app minimizada pasa a Offline. Se actualiza cada 30 s.
- **Ver como** (2026-12-19): el botón de cada tarjeta abre el sistema con los permisos reales de ese rol, sin guardar
  nada. Pone la cookie `gtg_ver_como` en ese navegador y la aplica el servidor (`deps._ver_como`): solo al
  administrador y solo para bajar permisos; toda escritura responde 423 `VIENDO_COMO`. Vale para todas las pestañas de
  ese navegador; se sale con «Salir de la vista», al cerrar sesión o al cerrar el navegador. Muestra los permisos del
  rol, no los datos de la persona: la campana, los chats y la autoridad de almacén siguen siendo los del administrador.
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
| Otorgar permisos funcionales | `OTORGAR_PERMISO_ALMACEN.cmd`, `OTORGAR_PERMISO_MASCOTA.cmd` (no hacen nada si el permiso ya está dado) |

- **Roles:**
  - `ADMINISTRADOR`: todo.
  - `CONTROL_CALIDAD`: Control Packing UL, OT en Garantías, Buscar, ficha en lectura, almacén y Ayuda.
  - `SOLICITANTE`: solo el almacén de repuestos.
  - `MARKETING`: **ve** los packings de Control Packing UL, descarga el informe de marketing y conversa en los chats de los packings.
  - `GARANTIAS`: ve los packings y conversa en ellos como MARKETING, y pide repuestos como SOLICITANTE.
  - `IMPORTACIONES`: ve los packings como MARKETING (con los datos de los contenedores), busca productos, abre la ficha en
    lectura y conversa en los chats de los packings. Sin almacén.
  - `OPERACIONES` (2026-12-18): sus descargas de contenedores (tablero, agenda, registro con reloj, calidad de datos;
    docs/OPERACIONES.md); packings y productos en lectura, y conversa en los chats de los packings. Sin almacén.
- **Rol y permisos:** cada usuario tiene **un** rol (qué pantallas ve) y puede tener permisos funcionales (algo extra
  dentro de lo que su rol ya alcanza, §15.2). El servidor los lee en **cada petición** (`get_session_user`,
  `require_permiso`): un cambio corta al instante, aunque la persona tenga la sesión abierta.
- **Quitar acceso:** en «Avanzado → Usuarios». Si la web no responde, en la PC servidora (sin registro):
  - permiso funcional: `backend\scripts\permisos_usuario.py USUARIO --revocar PERMISO`;
  - todo el acceso: `CREAR_ADMINISTRADOR.cmd deactivate --username USUARIO` (sirve para cualquier rol);
  - cambiar el rol solo se puede en la web.
- **Dispositivos:** con `DEVICE_APPROVAL_REQUIRED=false` (el valor por defecto), ingresar con la contraseña
  correcta aprueba el dispositivo solo. Se revocan en "Avanzado → Dispositivos": cierra su
  sesión, pero con la contraseña puede volver a entrar como dispositivo nuevo. Detalle en
  `docs/DEVICE_AUTHORIZATION.md`.
- **«Es mi celular»** (2026-12-12): quien lo marca confirma ahí cada dispositivo nuevo que entra con su usuario. Si alguien
  perdió su celular y no puede entrar: «Avanzado → Dispositivos» → «Quitar como celular de…» y «Revocar acceso». Si es
  JOLARTE, `scripts\recuperar_dispositivo_principal.py`. Detalle en `docs/DEVICE_AUTHORIZATION.md`.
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
| Fotos y archivos de los chats | `data\chat_adjuntos\` | Copia de archivos. Los mensajes están en la base auxiliar, pero sus fotos **solo** aquí |
| Fotos y datos de la app | `data\` completo (~6,9 GB) | Si hay espacio |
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
- **Ojo:** al fusionar en `master`, Cloudflare publica la página **al instante**. El backend sigue con la versión vieja
  hasta correr `ACTUALIZAR_DESDE_GITHUB.cmd`. Conviene hacer las dos cosas seguidas.
- Si algo falla tras un despliegue, primero se vuelve a la versión anterior (rama `respaldo-<commit>`) y
  después se diagnostica. Guía detallada: `docs/GUIA_ACTUALIZAR_PC.md`.
- Cada cambio deja una línea en `docs/BITACORA_CAMBIOS.md`.

---

## 15. Funciones del sistema

### 15.1 Pantallas

| Menú (grupo) | Ruta | Roles | Para qué |
|---|---|---|---|
| Dashboard | `/` | ADMIN | Resumen y pendientes del catálogo |
| Operaciones › Tablero / Agenda / Calidad de datos | `/operaciones`, `/operaciones/agenda`, `/operaciones/calidad`, `/operaciones/P2026-108` | ADMIN, OPERACIONES | Descargas de contenedores: registro (reloj), vencimientos, productividad y datos de importaciones que no cuadran (docs/OPERACIONES.md) |
| Productos › Buscar productos | `/buscar` | ADMIN, CALIDAD, IMPORTACIONES, OPERACIONES | Buscar y abrir la ficha (`/ficha?modelo=`) |
| Productos › Lista / Editar en grilla / Agregar | `/productos`, `/productos-grilla`, `/agregar` | ADMIN | Editar fichas (`/productos/editar?modelo=`) y dar altas |
| Productos › Historial | `/historial` | ADMIN | Operaciones de guardado y su detalle |
| Productos › Fichas TOGroup | `/administracion/fichas-togroup` | ADMIN | Lotes de scraping TOGroup + Copilot |
| Control de calidad › Control Packing UL | `/fotos-fuentes` | ADMIN, CALIDAD (MARKETING, GARANTIAS, IMPORTACIONES y OPERACIONES solo miran) | Fotos de manual, especificaciones y producto por packing; informes; botón «Crear OT en Garantías» en la hoja con observación |
| Repuestos › Almacén / Solicitudes / Kardex e I/O / Hoja | `/almacen`, `/almacen/solicitudes`, `/almacen/io`, `/almacen/hoja` | ADMIN, CALIDAD, SOLICITANTE, GARANTIAS | Stock, pedidos, movimientos y hoja tipo Excel |
| Repuestos › Guía de repuestos | `/almacen/guia` | En el menú: ADMIN, CALIDAD. Exige `ALMACEN_REPUESTOS` | Salidas del kardex en la plantilla del almacén |
| Avanzado › Modo híbrido, Actualizar DATA, Importar ZK, Conciliación, Migración CJ/CK/CL, Usuarios, Dispositivos, Estado técnico | `/hibrido`, `/administracion/...`, `/usuarios`, `/dispositivos`, `/estado` | ADMIN | Herramientas administrativas |
| Chats | `/chats` | todos (SOLICITANTE, solo los de sus solicitudes) | Los chats de packings y solicitudes juntos, con lo que falta leer; mandar fotos, archivos (10 MB) y tarjetas de repuesto o modelo; responder, reaccionar, reenviar, destacar y ver quién leyó; personalizar cada uno (docs/CHATS.md) |
| Mis avisos | `/mis-avisos` | todos | Qué llega al celular, chats silenciados y foto |
| Cuenta y tema | `/cuenta/contrasena` | los 6 roles | Contraseña, tema y animaciones |
| Ayuda | `/ayuda` | ADMIN, CALIDAD | Ayuda para el usuario |

Las fuentes son `frontend/src/app/router.tsx` (rutas) y `components/layout/navItems.ts` (menú). Los Casos se
quitaron el 2026-12-01: `/fotos-fuentes/casos` lleva a Control Packing UL. Una ruta sin
`roles` explícitos es solo para ADMINISTRADOR. La barrera real la pone siempre el backend.

### 15.2 Permisos funcionales (además del rol)

| Permiso | Quién lo tiene | Qué permite |
|---|---|---|
| `AUTORIDAD_CASOS` | EVENTURA | Hoy nada: era de los Casos, quitados el 2026-12-01 |
| `INFORMES_OT` | JSERNA | Hoy nada: era de los Casos |
| `ALMACEN_REPUESTOS` | JSERNA | Encargado del almacén |
| `MASCOTA` | Todos los usuarios activos (`OTORGAR_PERMISO_MASCOTA.cmd`; uno nuevo: volver a correrlo) | Ver la mascota y su chat «Escríbeme» (reglas y, con `MASCOTA_GEMINI_API_KEY`, Gemini; con el poder del rol, nunca guarda) |
| `MASCOTA_ARCHIVOS` | JOLARTE | La mascota con Gemini lee y busca en el código y los docs (solo lectura; nunca datos, `.env` ni logs) |

### 15.3 API (backend, prefijo → candado)

- **Sin candado / público:**
  - `/api/auth`: login, logout, me, change-password;
  - `GET /api/health/live|ready`.
- **Token propio:** `/api/lectura/productos`, para el Excel de diseño con `Bearer LECTURA_DISENO_TOKEN`. Sin token configurado responde 404.
- **Calidad o administrador:** `/api/products` (IMPORTACIONES: solo buscar y ver la ficha, `require_ver_productos`) y `/api/ot-packing` (OT en Garantías).
- **Packings:** `/api/fotos-fuentes`: calidad y administrador completo; MARKETING, GARANTIAS, IMPORTACIONES y OPERACIONES solo lectura, más los dos POST del informe de marketing y el chat del packing.
- **ADMIN y OPERACIONES:** `/api/operaciones` (`require_operaciones`); escribe solo en `descargas_operaciones`.
- **ADMIN, CALIDAD, SOLICITANTE y GARANTIAS:** `/api/almacen` (las acciones del encargado exigen `ALMACEN_REPUESTOS`, candado `require_almacen`). Todos los roles: `/api/mis-avisos`, `/api/notifications` y `/api/mascota`.
- **Administrador:**
  - productos y guardado: `/api/dashboard`, `/api/audit`, `/api/save`, `/api/history`, `/api/drafts`, `/api/exports`;
  - usuarios: `/api/admin/usuarios` (§11);
  - avisos de cada persona: `/api/mis-avisos` (docs/NOTIFICATIONS.md);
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

### 16.2 Fichas TOGroup + IA (Copilot o Gemini)

1. **Lote:** `RESOLVIENDO` → `SCRAPEANDO` (bot TOGroup: texto, medidas, manual, fotos) → `ESPERANDO_COPILOT`.
2. **IA:** se elige en Estado técnico. Copilot usa Chrome con perfil propio, cola y candado interproceso; Gemini va
   por API (docs/AISTUDIO_CEREBRO.md). La respuesta se normaliza y se
   interpreta en dos formas:
   - una **pregunta de auditoría**;
   - una **ficha** con seis secciones (ESPECIFICACIONES, APLICACION, RECOMENDACION, OBSERVACION, ACCESORIOS,
     EMPAQUE), más DESCRIPCION opcional, que genera una solicitud de cambio de descripción para WhatsApp.
3. **Repuestos `-SP-`:** el **recolector** lee AMS y togroup con su propio Chrome e inicia sesión solo.
   - AMS: cierra el aviso "Change Password" con Cancel, nunca lo cambia.
   - togroup: en un dispositivo nuevo pide captcha y código por correo, y eso lo hace una persona.
4. De `LISTO` a producción siempre hay un **clic humano** ("Guardado real").

### 16.3 Control Packing UL, OT en Garantías y almacén

- **Control Packing UL** (`foto_fuentes_service`):
  - modos `PACKING` / `INDEPENDIENTE`;
  - fotos `MAN`, `ESPEC`, `ALLI`, más observaciones y video;
  - veredicto `CONFORME` / `OBSERVACION`;
  - informes con las fotos a tamaño original.
- **OT en Garantías** (`ot_packing_service`; reemplazó a los Casos el 2026-12-01):
  - una observación se vuelve una OT real, con el usuario de Garantías de quien la crea (clave guardada cifrada);
  - estados `ENVIANDO`, `CREADA`, `FALLIDA` e `INCIERTA`;
  - una `INCIERTA` nunca se reintenta: se revisa en Garantías;
  - se apaga dejando vacío `GARANTIAS_CLAVE_CIFRADO` en `.env`.
- **Almacén:**
  - todo en la base auxiliar;
  - el stock es la suma del kardex (protegido por triggers);
  - solicitudes `ENVIADA → APROBADA/RECHAZADA → ENTREGADA` (o `CANCELADA`);
  - guía de repuestos: exporta las salidas del kardex y lee RUC, razón social y técnico de Garantías.

---

## 17. Riesgos conocidos y mejoras recomendadas

| Riesgo (verificado el 2026-11-06; filas de Cloudflare y disco, el 2026-12-02) | Impacto | Recomendación |
|---|---|---|
| **No hay arranque sin intervención:** `AutoAdminLogon=0`; el sistema depende de que alguien inicie sesión | Tras un corte o un reinicio nocturno, cae hasta que llega alguien | Mudar a un servidor (§18), o decidir inicio automático de sesión / servicio de Windows (decisión del responsable y de TI: tiene implicaciones de seguridad) |
| La BIOS puede no encender la PC sola tras un corte | Lo mismo | TI: revisar la opción "Restore on AC power loss" y considerar un UPS |
| El backend vive en una ventana de consola de la sesión del usuario | Cerrar la ventana o la sesión lo apaga | Correrlo como servicio en el servidor definitivo |
| La entrada pública depende de un solo túnel (`cloudflared`) y de la cuenta de Cloudflare del responsable | Si falla, los celulares no entran | `INSPECTOR_CONEXION.cmd` para tener registro; vuelta atrás: el Funnel (comentario en `netlify.toml`) |
| **Logs perdidos:** los módulos que usan `logging.getLogger(__name__)` (por ejemplo el recolector de repuestos y el pipeline TOGroup) no escriben en `backend.log` | Sus fallas no dejan rastro | Corregir en código (pendiente) |
| `backups\` no se limpia solo | Crece el disco (366 MB, ~259 GB libres) | Política de limpieza decidida por el responsable |
| PC con 7,8 GB de RAM y varios Chrome de Selenium | Con poca memoria libre, las automatizaciones se vuelven lentas o se cortan | Cerrar Chrome que no se usen; servidor con más RAM |
| Las imágenes de productos están en el OneDrive personal del responsable | Si se desincroniza, faltan imágenes | Moverlas a una carpeta de la empresa (§18) |

---

## 18. Migración a un servidor de la empresa

**Objetivo:** que GTG.BIDATA corra en un equipo que no se apague. Hoy corre en una PC que se apaga, y mientras
está apagada nadie puede trabajar.

### 18.1 Requisitos

| Requisito | Por qué |
|---|---|
| **Windows** (Server 2019+ o Windows 10/11 Pro) | Scripts `.cmd`, candados de archivo de Windows, Chrome/Selenium. **No necesita Excel instalado.** |
| Python 3.10, Node.js 24, Git, Google Chrome | Las mismas versiones que el equipo actual |
| ≥ 8 GB de RAM (mejor 16), ≥ 30 GB libres | ~7 GB de datos hoy, más crecimiento |
| Sin suspensión; reinicios de Windows Update programados y conocidos | Tras cada reinicio hay que arrancar (o tener arranque automático) |
| Un usuario de Windows fijo, con la sesión siempre iniciada | Chrome de Copilot y del recolector usan perfiles con sesión |
| Acceso a `\\192.168.2.30\Productos SAFARI - Informacion` | BIGDATA y la copia para diseño |
| Salida 443 a GitHub, Supabase, Netlify, Cloudflare, Microsoft Copilot, Google (Gemini), togroup y AMS; y acceso al Garantías de la red interna | No necesita puertos de entrada |
| Permiso para instalar `cloudflared` como servicio (o una URL HTTPS equivalente de TI) | Acceso desde los celulares |

**Decisiones del responsable antes de mudar:**
- imágenes de productos (OneDrive o carpeta de red);
- cuentas de Copilot, togroup y AMS en el servidor;
- cuenta de Cloudflare (dueña de `gtgbidata.org` y del túnel);
- fecha del corte.

### 18.2 Pasos

**Preparación (sin cortar nada):**
1. Instalar Python 3.10, Node 24, Git y Chrome, y desactivar la suspensión.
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
7. Dejar `cloudflared` listo para instalar en el servidor. No conectarlo al túnel todavía: con dos equipos en el
   mismo túnel, las peticiones se reparten entre los dos.

**Corte (fuera de horario, con autorización del responsable):**
8. `DETENER_GTG.cmd` en la PC vieja.
9. Copiar al servidor:
   - los Excel, `data\`, `backups\` y el `.env` adaptado;
   - los perfiles de Chrome conviene recrearlos iniciando sesión de nuevo.

   Comparar los hashes antes y después (`certutil -hashfile ARCHIVO SHA256`).
10. Restaurar `WRITE_ENABLED=true` y ejecutar `ARRANCAR_GTG.cmd` en el servidor.
11. Detener `cloudflared` en la PC vieja e instalarlo en el servidor con el mismo túnel. La dirección
    `api.gtgbidata.org` no cambia, así que `netlify.toml` tampoco. Corregir los documentos que mencionan
    `desktop-qsrknno`.
12. Iniciar sesión en Copilot, togroup y AMS en los Chrome del servidor.
13. Verificar:
    - la prueba de §6;
    - un ingreso desde un celular con datos móviles;
    - un guardado real chico, comprobando que el hash del XLSM cambie y quede en el historial.

**Vuelta atrás:** detener el servidor y su `cloudflared`, y arrancar los dos en la PC vieja. Si se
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
- **Trampas verificadas:** Cloudflare responde 403 (error 1010) a scripts con el User-Agent `Python-urllib`; Cloudflare Free corta subidas de más de 100 MB; "error 500" de la mascota sin 5xx en el backend; logs de `__name__` fuera de `backend.log`; aviso de AMS; verificación de dispositivo de togroup; poca RAM con varios Chrome.

## Anexo B — Referencias

- **Reglas e historia:**
  - `docs/REGLAS_ANTES_DE_CADA_PROMPT.md` (reglas nacidas de caídas reales);
  - `docs/HISTORIAL_TECNICO_2026.md` y `docs/BITACORA_CAMBIOS.md`.
- **Operación remota e incidentes:**
  - `docs/TAILSCALE_FUNNEL_OPERATIONS.md` (histórico; solo si se vuelve al Funnel);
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
