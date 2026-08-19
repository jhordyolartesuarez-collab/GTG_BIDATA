# Checklist de aceptación -- fase UX remota (2026-08-06)

Ver el reporte final de la sesión para cifras completas. Este documento es el checklist verificable, para
auditar rápido qué quedó demostrado con pruebas automatizadas/medición directa y qué quedó pendiente de
verificación manual.

## Objetivo A -- Dashboard

- [x] Endpoint consolidado `GET /api/dashboard/complete` implementado y reutiliza `dashboard_service` (una
      sola pasada sobre `_iter_evaluated_products`).
- [x] Equivalencia numérica con los 5 endpoints antiguos, verificada por prueba automatizada
      (`test_completo_coincide_con_endpoints_individuales`, servicio y API).
- [x] Medición real: ~18.4s (5 llamadas secuenciales, antes) → ~3.9s (1 pasada, sin caché) → ~9ms (con caché
      de proceso).
- [x] Caché de proceso invalidada por huella de origen (XLSM+ZK), probada con un XLSM simulado modificado.
- [x] Frontend migrado a una sola `useQuery`; skeleton, botón Reintentar, hora de última actualización.
- [x] Endpoints antiguos conservados (`test_endpoints_individuales_se_conservan_por_compatibilidad`).
- [ ] Medición real vía Tailscale Funnel del endpoint nuevo -- **no ejecutada esta sesión** (ver limitación).

## Objetivo B -- Errores exactos en la ficha

- [x] Fila exacta marcada dentro del documento (Campo sin Valor / Valor sin Campo / hueco intermedio),
      apagable con "Mostrar revisión".
- [x] Panel de errores con número de pareja, encabezados, etiqueta/valor actuales, severidad, bloqueante,
      "Ir al campo".
- [x] ACTUAL y PROPUESTA nunca mezclan errores (recalculado por vista, probado).
- [x] "Ir al campo" hace scroll + resaltado temporal dentro de la ficha, y sigue invocando el mismo
      `onFocusField` que ya usan `ProductEditPage`/`ProductExcelGrid`/`AddProductsPage`/`HybridPage`.
- [x] Ninguna especificación completa → se resalta el bloque completo de ESPECIFICACIONES.
- [x] `TechnicalSheetDocument.css` (plantilla comercial) sin ninguna línea modificada.

## Objetivo C -- Workspace de búsqueda/edición

- [x] Búsqueda masiva persiste (texto, tipo, resultados) al navegar fuera y volver a `/buscar`.
- [x] Selección/scroll se restauran.
- [x] Anterior/Siguiente entre resultados encontrados, con Modelo/SKU del vecino, deshabilitados en los
      extremos.
- [x] Cambios sin auditar se guardan en el workspace al navegar (Anterior/Siguiente/Volver/desmontaje).
- [x] Cambios de varios productos se acumulan; "Auditar todos los cambios" genera una auditoría previa
      conjunta reutilizando `AuditPreviewPanel`.
- [x] Limpieza al cerrar sesión y ante un 401 inesperado.
- [x] Confirmación nativa antes de descartar cambios locales al iniciar una búsqueda nueva.
- [x] Recarga directa del editor sin workspace: sigue funcionando, oculta Anterior/Siguiente, muestra
      "Volver a búsqueda general".
- [ ] Verificación en navegador real (login → buscar → editar → volver → Anterior/Siguiente) -- **no
      ejecutada esta sesión** (ver limitación: no se pudo crear una cuenta de prueba desechable sin acceso
      interactivo a la terminal para la contraseña oculta). Cubierto por 12 pruebas unitarias del módulo de
      estado (`searchWorkspace.test.ts`) + lectura cuidadosa del código, no por Playwright real.

## Objetivo D -- Rediseño visual

- [x] Login con gradiente sutil + tarjeta translúcida (`backdrop-filter`), "Cogito, ergo sum" +
      "Datos que se comprenden..." + "GTG — Glory To God".
- [x] AppShell (header/sidebar/drawer) con superficies translúcidas moderadas.
- [x] Fallback sin `backdrop-filter` (`@supports not`) y `prefers-reduced-motion`.
- [x] AG Grid y ficha técnica comercial sin ningún cambio visual.
- [ ] Auditoría con axe-core -- **no ejecutada** (no estaba instalado; se optó por no agregar la dependencia
      en esta fase, ver `docs/GTG_BIDATA_VISUAL_SYSTEM.md`).
- [ ] Capturas de pantalla en `reports/frontend/ux-improvements/` -- **no generadas** (requiere navegador
      real autenticado, misma limitación que el punto anterior).

## Restricciones (todas respetadas, verificado)

- [x] `WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false` sin cambios en `.env`.
- [x] Hashes de ambos Excel idénticos antes/después de toda la sesión (verificado dos veces, al inicio y
      antes de cerrar).
- [x] Ningún Excel abierto ni modificado; ninguna macro ejecutada; ningún `openpyxl.save()` llamado.
- [x] No se accedió a `\\192.168.2.30\...`.
- [x] No se activó Tailscale Funnel en esta sesión (no fue necesario para el trabajo de código; medición
      remota queda pendiente).
- [x] No se tocó la plantilla comercial de la ficha técnica fuera de la capa de revisión.
- [x] No se agregó "Cogito, ergo sum" dentro del documento reproducido.

## Pruebas automatizadas

- Backend: ver cifra exacta en el reporte final (suite completa ejecutada, incluye 20 pruebas nuevas de
  `/api/dashboard/complete`).
- Frontend: 179/179 Vitest en verde (incluye 12 de `searchWorkspace`, 7 nuevas + 3 actualizadas de la ficha
  técnica, 4 del dashboard consolidado).
- Lint: 0 errores (6 advertencias preexistentes de `react-refresh/only-export-components`, ninguna nueva).
- Typecheck: 0 errores.
- Build de producción: exitoso.
- Playwright (flujos 1-4 de la sección 20 del encargo): **no ejecutados** esta sesión.

## Clasificación

**APROBADO CON ADVERTENCIAS** -- las 4 correcciones funcionales están implementadas, probadas a nivel
unitario/integración y con medición real de rendimiento del backend; lo que falta es exclusivamente
verificación end-to-end en navegador real (Playwright + captura de pantalla + medición por Funnel), bloqueada
en esta sesión por no poder crear de forma segura una cuenta de administrador desechable (requiere contraseña
oculta interactiva, imposible de automatizar sin violar la política de "nunca generar contraseñas").
