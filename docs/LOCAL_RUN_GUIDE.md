# LOCAL_RUN_GUIDE.md — Guía de ejecución y aceptación manual local (Etapa 7, 2026-08-05)

Guía práctica para levantar BD_MEJORADA en local y validarlo manualmente. Todo en modo de prueba: **el Excel original nunca se modifica** (`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `POST /api/save/commit` siempre `503`).

## 0. Requisitos previos (una sola vez)

```
# Backend
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Frontend
cd frontend
npm install
cd ..

# Administrador (ver docs/ADMIN_MANAGEMENT.md)
backend\.venv\Scripts\python.exe scripts\create_admin.py create --username admin
```

## 1. Iniciar la aplicación

```
.\scripts\start_development.ps1
```

Valida que `backend\.venv` y `frontend\node_modules` existan, que los puertos 8000/5173 estén libres (o ya sean del propio proyecto), y arranca ambos procesos en segundo plano con sus PID guardados en `logs\backend.pid` / `logs\frontend.pid`. Para elegir otros puertos: `.\scripts\start_development.ps1 -BackendPort 8001 -FrontendPort 5174`.

## 2. Abrir el frontend

Navegador en `http://127.0.0.1:5173`. **Usa `127.0.0.1`, no `localhost`** (ver `docs/AUTHENTICATION.md` sección 3 — de lo contrario la cookie de sesión no viaja entre orígenes).

## 3. Iniciar sesión

Con el usuario y contraseña creados en el paso 0. Verifica: aparece el nombre de usuario en el encabezado, aparece el aviso "MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO".

## 4. Revisar el dashboard

Indicadores (total de productos, por línea de negocio, AVANCE/VIGENTE/FT.WEB propuestos) deben cargar con datos reales (7,571 productos). Prueba los filtros y, si aplica, los rankings por marca/familia.

## 5. Buscar un Modelo

En "Buscar", introduce un Modelo real existente (por ejemplo uno de los usados en etapas anteriores, `241208`). Debe mostrar la ficha completa.

## 6. Buscar un SKU

Igual, con un SKU real existente. Prueba también un Modelo inexistente (`ZZZ-NO-EXISTE-9999`) — debe responder "no encontrado", no un error.

## 7. Pegar varios Modelos (búsqueda masiva)

En la búsqueda masiva, pega una lista de Modelos reales (uno por línea). Verifica que distingue encontrados/no encontrados/duplicados.

## 8. Editar un campo

Abre un producto real, cambia un campo Campo/Valor no crítico (por ejemplo, un texto secundario) **sin guardar realmente** — el flujo se detiene en auditoría previa/dry-run, nunca escribe el Excel. Marca claramente que es una prueba (por ejemplo, agrega una palabra como "PRUEBA-ETAPA7" al final del texto) para no confundirlo con un cambio real, ya que de todas formas nunca se persiste.

## 9. Borrar una celda

En el mismo editor, vacía un campo Campo/Valor y confirma que la auditoría previa lo marca como "BORRADO".

## 10. Revisar la auditoría previa

El panel debe mostrar: cambios detectados, campos calculados (AVANCE/VIGENTE/FT.WEB) marcados como "CALCULADO AUTOMÁTICAMENTE" (solo lectura), y cualquier error bloqueante (por ejemplo, un Campo sin su Valor correspondiente).

## 11. Ejecutar dry-run

Con la auditoría previa sin errores bloqueantes, ejecuta el dry-run. Verifica en el resultado: **"Original modificado: NO"**, **"Reemplazo ejecutado: NO"**, "Temporal verificado: SÍ", `operation_id` visible, estado `REPLACE_DISABLED`.

## 12. Revisar el historial

En "Historial", la operación de dry-run recién ejecutada debe aparecer con tu usuario, estado `REPLACE_DISABLED`, y el detalle de transiciones/cambios al abrirla.

## 13. Probar la versión móvil

DevTools del navegador (F12 → modo responsive) en 390×844. Verifica: el menú se convierte en un botón "☰" que abre un panel lateral (drawer), el banner de modo de prueba sigue visible, el editor de producto es utilizable con el teclado táctil (sin elementos cortados fuera de pantalla).

## 14. Cerrar sesión

Botón "Cerrar sesión" en el encabezado. Verifica que redirige a `/login` y que intentar volver atrás con el navegador no muestra contenido protegido (debe redirigir de nuevo a login).

## 15. Detener la aplicación

```
.\scripts\stop_development.ps1
```

Detiene únicamente los procesos que `start_development.ps1` inició (por PID registrado en `logs\*.pid` y sus procesos hijos) — nunca procesos ajenos.

## Comandos de apoyo

- **Ver estado sin detener nada**: `.\scripts\check_status.ps1` (agrega `-Tail 100` para más líneas de log).
- **Correr toda la suite automatizada de una vez**: `.\scripts\run_acceptance.ps1` (pytest + vitest + lint + typecheck + build + Playwright crítico, con verificación de hash del Excel antes/después). Usa `-SkipPlaywright` para omitir la parte más lenta.

## Modo producción local (un solo origen, sin PowerShell) -- fase 2026-08-05

Alternativa a levantar backend y frontend por separado: un solo proceso sirve ambos bajo `http://127.0.0.1:8000`. Ver `docs/LOCAL_PRODUCTION_BUILD.md` para el detalle completo.

```
CONSTRUIR_FRONTEND.cmd
INICIAR_BD_MEJORADA_PRODUCCION.cmd
ESTADO_BD_MEJORADA_PRODUCCION.cmd
DETENER_BD_MEJORADA_PRODUCCION.cmd
```

Estos y los equivalentes de desarrollo (`INICIAR_BD_MEJORADA.cmd`/`ESTADO_BD_MEJORADA.cmd`/`DETENER_BD_MEJORADA.cmd`, en la raíz del proyecto) son `.cmd` puro -- doble clic o `cmd.exe`, sin necesidad de PowerShell para la operación normal del día a día. Los scripts `.ps1` de esta sección siguen existiendo y funcionando, pero ya no son necesarios.

## Qué NUNCA debe ocurrir durante esta guía

- Que el hash SHA-256 de `Información de datos técnicos.xlsm` o `ZK_ORDENAMIENTO.xlsx` cambie en cualquier punto (verificable con `Get-FileHash`).
- Que aparezca un botón o mensaje de "guardado real" habilitado — siempre debe decir "PRÓXIMAMENTE" y estar deshabilitado.
- Que `POST /api/save/commit` responda algo distinto de `503`.
