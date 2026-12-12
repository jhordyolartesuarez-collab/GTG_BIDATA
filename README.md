# GTG.BIDATA

Aplicación web interna de SAFARI: fichas técnicas de productos, control de calidad de packings, fichas TOGroup y
almacén de repuestos. Está en producción y la usa el equipo desde la oficina y desde el celular.

> **Antes de tocar nada:** leer [docs/REGLAS_ANTES_DE_CADA_PROMPT.md](docs/REGLAS_ANTES_DE_CADA_PROMPT.md). La
> carpeta `BD_MEJORADA` de la PC servidora **es producción**, no un borrador.

Esta página es corta a propósito. El detalle y el estado del día viven en `docs/` y en `CLAUDE.md`, no aquí.

## Qué hace

| Parte | Para qué | Detalle |
|---|---|---|
| Productos | Buscar, editar y dar de alta fichas; guardado real en el Excel | [SAFE_SAVE_PIPELINE](docs/SAFE_SAVE_PIPELINE.md) |
| Control Packing UL | Fotos y videos por packing, revisión de calidad e informes PDF | [CAPTURA_FUENTES_EQUIPO](docs/CAPTURA_FUENTES_EQUIPO.md) |
| OT en Garantías | Una observación de calidad se vuelve una Orden de Trabajo real | [OT_GARANTIAS](docs/OT_GARANTIAS.md) |
| Fichas TOGroup | Arma fichas de productos nuevos con IA (Copilot o Gemini) | [AISTUDIO_CEREBRO](docs/AISTUDIO_CEREBRO.md) |
| Almacén de repuestos | Stock, kardex, solicitudes con chat y guía de repuestos | [ALMACEN_REPUESTOS](docs/ALMACEN_REPUESTOS.md) |
| Mascota | Señala errores y ayuda por chat; nunca guarda por su cuenta | [MASCOTA](docs/MASCOTA.md) |

## Cómo está armado

```
Celular o PC  →  Cloudflare (la página)  →  Cloudflare Tunnel  →  backend en la PC servidora
                 app.gtgbidata.org          /api/*                127.0.0.1:8000
                                                                     │
                                          Excel + ZK (los datos) ────┤
                                          SQLite (usuarios, historial, almacén…)
```

- **Backend:** Python y FastAPI, en `backend/`. **Frontend:** React y TypeScript, en `frontend/`.
- **La fuente de verdad de los productos es el Excel** (`BD_PRODUCTOS`) más `ZK_ORDENAMIENTO.xlsx`. Solo los
  escribe el guardado seguro de la aplicación.
- **La configuración va en `.env`.** Tiene claves: nunca se sube a GitHub ni se comparte. Plantilla: `.env.example`.

## Carpetas

| Carpeta | Qué hay |
|---|---|
| `backend/` | API, servicios, scripts de usuarios y pruebas |
| `frontend/` | La página web |
| `docs/` | Toda la documentación (también es el vault de Obsidian) |
| `scripts/` | Diagnóstico y medición |
| `supabase/` | Espejo de solo lectura |
| `data/`, `backups/`, `logs/`, `locks/` | Datos de la aplicación. No se tocan a mano ni se suben a GitHub |

## Operar la PC servidora

Son archivos de doble clic, en la raíz del proyecto:

| Quiero… | Archivo |
|---|---|
| Encender | `ARRANCAR_GTG.cmd` |
| Apagar | `DETENER_GTG.cmd` |
| Ver si está funcionando | `ESTADO_GTG_BIDATA_REMOTO.cmd` |
| Vigilar la conexión | `INSPECTOR_CONEXION.cmd` |
| Publicar una versión nueva | `ACTUALIZAR_DESDE_GITHUB.cmd` |

Si algo se cae: [docs/MANUAL_TECNICO_GTG_BIDATA.md](docs/MANUAL_TECNICO_GTG_BIDATA.md), sección 8.

## Cambiar el código

1. Trabajar en **otra carpeta** (un clon o un `git worktree`), nunca en la de producción.
2. Crear una rama y probar solo lo que se tocó:

   ```
   backend\.venv\Scripts\python.exe -m pytest backend/tests/<archivo_del_area>.py
   cd frontend
   npm run typecheck
   npm run lint
   npm test
   ```

   No correr `npm run build` en la carpeta de producción: publica la página.
3. Agregar una línea arriba en [docs/BITACORA_CAMBIOS.md](docs/BITACORA_CAMBIOS.md).
4. Abrir un Pull Request. **Al fusionarlo en `master`, Cloudflare publica la página al instante.** El backend sigue
   con la versión vieja hasta correr `ACTUALIZAR_DESDE_GITHUB.cmd`.

## Dónde buscar

| Necesito… | Documento |
|---|---|
| Operar, diagnosticar caídas, entender pantallas y roles | [MANUAL_TECNICO_GTG_BIDATA](docs/MANUAL_TECNICO_GTG_BIDATA.md) |
| Dar soporte sin Jhordy | [SOPORTE_SIN_JHORDY](docs/SOPORTE_SIN_JHORDY.md) |
| Actualizar la PC paso a paso | [GUIA_ACTUALIZAR_PC](docs/GUIA_ACTUALIZAR_PC.md) |
| Reglas que no se rompen y estado actual | [CLAUDE.md](CLAUDE.md) |
| Qué cambió y cuándo | [BITACORA_CAMBIOS](docs/BITACORA_CAMBIOS.md) |
| Cualquier otro tema | [INDEX](docs/INDEX.md) |
| Historia del proyecto por fases | [HISTORIAL_TECNICO_2026](docs/HISTORIAL_TECNICO_2026.md) |
