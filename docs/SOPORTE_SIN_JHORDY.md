# Soporte de GTG.BIDATA cuando Jhordy no está

Guía para quien tenga que mantener el sistema funcionando en ausencia de Jhordy (JOLARTE). Se lee de arriba
abajo la primera vez; después basta la tabla de la sección 4. Si algo no está aquí, **no improvisar**: dejar el
sistema como está, anotar lo que se vio y esperar (sección 7).

## 1. Qué es, en una línea por pieza

| Pieza | Qué es | Dónde |
|---|---|---|
| PC servidora | `DESKTOP-QSRKNNO`. Sirve la app a todo el equipo. Si se apaga, nadie trabaja. | Oficina |
| Carpeta de producción | `Documents\BD_MEJORADA`. Es la que sirve al equipo, **no es un borrador**. | PC servidora |
| Backend | Python (FastAPI/uvicorn) en `127.0.0.1:8000`. Sirve también la web (`frontend\dist`). | PC servidora |
| Acceso remoto | `https://app.gtgbidata.org` (celulares y fuera de la oficina). De respaldo, `https://gtg-bidata.netlify.app`, que corta rutas que tardan >26 s. | Internet |
| Túnel | Cloudflare Tunnel: `api.gtgbidata.org` → la PC. Servicio de Windows `cloudflared`, arranca solo. El Tailscale Funnel ya no se usa. | PC servidora |
| Excel productivo (XLSM) y ZK | Fuente de verdad de los productos. Rutas en `.env` (`EXCEL_PATH`, `ZK_PATH`). | `C:\GTG_BIDATA_DATOS` en la PC servidora |
| Base auxiliar (SQLite) | Usuarios, historial, borradores, almacén, avisos. | `data\` |
| Código | GitHub (repo privado). Todo cambio entra por Pull Request. | GitHub |

## 2. Lo que NUNCA se hace (cada regla nace de una caída real)

1. **No editar el Excel productivo ni el ZK a mano** mientras el sistema está arriba, ni agregarle fórmulas.
2. **No editar nada dentro de `Documents\BD_MEJORADA`**: ni archivos, ni cambiar de rama, ni `git pull` a mano.
   Las actualizaciones solo con `ACTUALIZAR_DESDE_GITHUB.cmd` (sección 5).
3. **No borrar `data\`, `logs\`, `.env`** ni archivos `.sqlite3`. No editar la base SQLite.
4. **No ejecutar `npm run build`** a mano: eso despliega el frontend en vivo.
5. **No usar** `git reset --hard`, `git clean`, ni "borrar y volver a clonar".
6. **Conciliación** (`/administracion/conciliacion`): si aparece un guardado en estado incierto, **no forzar,
   no cerrar Excel a la fuerza, no reintentar**. Se espera a Jhordy (ver `RECONCILIATION_INCIDENT_RUNBOOK.md`).
7. **No reiniciar el backend en horario de trabajo** sin avisar al equipo: corta a quien está guardando.
   Si un guardado está en curso, esperar a que termine.
8. **No compartir** el contenido de `.env`, contraseñas ni claves por chat o correo.

## 3. Operación diaria

Todos los `.cmd` están en la raíz de `Documents\BD_MEJORADA` y se ejecutan con doble clic (o desde CMD).
`GTG.cmd` muestra un menú con todos.

| Quiero... | Ejecutar |
|---|---|
| Arrancar todo (local + remoto) | `ARRANCAR_GTG.cmd` |
| Detener todo | `DETENER_GTG.cmd` |
| Ver si está arriba (solo lectura) | `ESTADO_GTG_BIDATA_REMOTO.cmd` |
| Vigilar cada tramo de la conexión (solo lectura) | `INSPECTOR_CONEXION.cmd` |
| Cortar el acceso YA (sospecha de intruso; corta a **todos**) | `DETENER_GTG.cmd` |
| Actualizar a la última versión de GitHub | `ACTUALIZAR_DESDE_GITHUB.cmd` (sección 5) |

**Tras encender o reiniciar la PC, alguien tiene que iniciar sesión en Windows como CALIDAD.** Ahí el acceso
directo de Inicio ejecuta `ARRANCAR_GTG.cmd` solo. Si la ventana no aparece, ejecutarlo a mano.

### Cómo comprobar que "funciona" de verdad

En Git Bash, en la PC servidora:

```bash
# 1) El backend (tiene que dar 200)
curl -s -o /dev/null -w "local -> %{http_code}\n" http://127.0.0.1:8000/api/health/live
# 2) Cloudflare -> PC (200)
curl -s -o /dev/null -w "cloudflare -> %{http_code}\n" -m 30 https://api.gtgbidata.org/api/health/live
# 3) El camino real del equipo (tiene que devolver JSON con "vivo": true, no HTML)
curl -s -m 30 https://app.gtgbidata.org/api/health/live
# 4) El servicio del túnel (RUNNING)
sc query cloudflared
```

La prueba de oro sigue siendo: **abrir la app desde un celular con datos móviles (sin WiFi de la oficina)**.

## 4. Síntoma → qué hacer

| Síntoma | Causa más probable | Qué hacer |
|---|---|---|
| Nadie entra, ni en la oficina | Backend apagado (PC reiniciada, corte de luz) | `ESTADO_GTG_BIDATA_REMOTO.cmd`; si dice INACTIVO, `ARRANCAR_GTG.cmd`. |
| En la PC servidora entra, en el celular no | Servicio `cloudflared` detenido, sin internet, o Netlify caído | Prueba de la sección 3. Si `sc query cloudflared` no dice RUNNING, TI lo inicia en `services.msc`. |
| Netlify da 502 | La PC está apagada o arrancando, o el túnel está caído | Igual que la fila anterior. |
| Netlify da 504 en informes o Fichas TOGroup | Netlify corta a ~26 s | Normal: la app reintenta. Si urge, hacerlo en la PC servidora (`http://127.0.0.1:8000`). |
| "Database is locked" o todo muy lento | Un guardado grande en curso | **Esperar**. No reiniciar: mata el guardado. Ver `logs\backend.log`. |
| Banner de conciliación / guardado incierto | Un guardado se cortó a mitad | **No tocar**. Avisar que no guarden ese producto; esperar a Jhordy. |
| "Archivo abierto" al guardar | Alguien tiene el Excel productivo abierto | Pedir que lo cierre (normalmente), y reintentar desde la app. |
| Usuario olvidó la contraseña (admin) | — | `CREAR_ADMINISTRADOR.cmd reset-password --username NOMBRE` (pide la clave oculta). |
| Usuario nuevo de un dispositivo no entra | Dispositivo revocado | Un administrador lo revisa en `/dispositivos`. |
| Fichas TOGroup / Copilot trabado | Sesión de Copilot o scraper colgado | Cancelar el lote desde la pantalla. Si no responde, esperar a Jhordy (no matar procesos a mano). |
| Algo se rompió justo tras actualizar | Versión nueva con fallo | Sección 6 (volver atrás). Primero restablecer, después investigar. |

Logs útiles (solo leer): `logs\backend.log` (errores 500 aparecen como `Traceback`/`ERROR`),
`logs\backend_remote_v2.log` (arranque remoto), `logs\tiempos_peticiones.log` (lentitud).

## 5. Actualizar a una versión nueva

1. El cambio tiene que estar **mergeado en `master` en GitHub** (Pull Request aprobado).
2. Avisar al equipo y hacerlo fuera de horario si se puede.
3. Doble clic en `ACTUALIZAR_DESDE_GITHUB.cmd`, leer lo nuevo, escribir `SI`.
   El script detiene, crea la rama de respaldo `respaldo-<commit>`, copia la base a `%USERPROFILE%\respaldo_gtg`,
   construye y arranca. Si el build falla, vuelve solo a la versión anterior.
4. Comprobar con la sección 3 y mirar `logs\backend.log` unos minutos.

Si el script dice que hay archivos modificados a mano, **se detiene sin tocar nada**: no forzarlo, avisar a Jhordy.

## 6. Volver atrás tras una actualización mala

Preferido (deja rastro): en GitHub, en el Pull Request que causó el problema, botón **Revert** → mergear ese
nuevo PR → `ACTUALIZAR_DESDE_GITHUB.cmd`.

Emergencia (sin GitHub a mano), desde CMD en la carpeta del proyecto:

```cmd
DETENER_GTG.cmd
git branch --list "respaldo-*"
git switch respaldo-<commit_que_mostro_el_script>
CONSTRUIR_FRONTEND.cmd
ARRANCAR_GTG.cmd
```

Esto no borra nada (la versión nueva sigue en `master`). Avisar a Jhordy: la carpeta queda fuera de `master` y
la próxima actualización exige volver con `git switch master`. La base auxiliar **no** se restaura salvo que lo
pida Jhordy (se perderían movimientos de almacén y avisos posteriores).

## 7. Cuándo NO tocar nada y escalar

- Cualquier cosa con **conciliación**, Excel productivo dañado, o hashes que no coinciden.
- Mensajes que no entiendes en `logs\backend.log`.
- Sospecha de acceso no autorizado: `DETENER_GTG.cmd` (apaga el backend: corta a todos) y avisar.
  Procedimiento: `REMOTE_INCIDENT_RESPONSE.md`.

Al escalar, mandar: hora, qué se vio (captura), qué se ejecutó y su salida. "No sé todavía" es una respuesta
válida; un diagnóstico inventado provoca otra caída.

## 8. Si el soporte lo hace con Claude Code

Abrir Claude Code en una **copia** del repo (nunca dentro de `Documents\BD_MEJORADA` para editar). El proyecto
ya trae las reglas (`CLAUDE.md`, `docs/REGLAS_ANTES_DE_CADA_PROMPT.md`) y subagentes de solo lectura
(`verificador`, `revisor`, `auditor-hash`).

Para no gastar tokens leyendo todo el código, usar el grafo **graphify** (clon de master en
`Documents\GTG_GRAPHIFY`):

```bash
cd ~/Documents/GTG_GRAPHIFY
git pull --ff-only && GRAPHIFY_BACKEND=none ~/.local/bin/graphify update .   # si quedó atrás de master
~/.local/bin/graphify query "dónde se valida X" --budget 1200
~/.local/bin/graphify explain "safe_save"
```

No leer `graphify-out/GRAPH_REPORT.md` entero (~200 KB). Todo cambio: rama → PR → merge → sección 5.

## 9. Más detalle

- Reglas de producción: `REGLAS_ANTES_DE_CADA_PROMPT.md`
- Actualizar paso a paso: `GUIA_ACTUALIZAR_PC.md`
- Incidentes de acceso: `REMOTE_INCIDENT_RESPONSE.md` (los pasos del Funnel son históricos)
- Manual técnico completo: `MANUAL_TECNICO_GTG_BIDATA.md`
- Guardado incierto: `RECONCILIATION_INCIDENT_RUNBOOK.md`
- Uso de la app: `USER_GUIDE.md`
- Mapa de todos los documentos: `INDEX.md`
