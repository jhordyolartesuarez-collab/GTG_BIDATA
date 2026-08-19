# LOCAL_ACCEPTANCE_CHECKLIST.md — Checklist de aceptación local (Etapa 7, 2026-08-05)

Checklist para validar manualmente una instalación local de BD_MEJORADA antes de darla por aceptada. Sigue el flujo de `docs/LOCAL_RUN_GUIDE.md`. Marca cada casilla solo tras comprobarla realmente en el navegador — no marques por inferencia.

## A. Inicio

- [ ] Backend inicia (`.\scripts\start_development.ps1` o manualmente) sin errores en `logs\backend.err.log`.
- [ ] Frontend inicia sin errores en `logs\frontend.err.log`.
- [ ] `.\scripts\check_status.ps1` reporta ambos procesos "EN EJECUCION" y ambos puertos respondiendo.
- [ ] Página "Estado técnico" (`/estado` o equivalente) muestra backend disponible, Excel principal accesible, ZK accesible.

## B. Autenticación

- [ ] Login correcto (usuario/contraseña válidos) entra al dashboard.
- [ ] Login incorrecto muestra error sin revelar si el usuario existe.
- [ ] Tras `MAX_LOGIN_ATTEMPTS` fallidos consecutivos, la cuenta queda bloqueada temporalmente con mensaje de espera.
- [ ] Logout cierra la sesión y redirige a `/login`.
- [ ] Tras logout, intentar acceder a una ruta protegida por URL directa redirige a `/login`.
- [ ] El nombre de usuario autenticado aparece en el encabezado.

## C. Dashboard

- [ ] Indicadores numéricos cargan con datos reales (7,571 productos).
- [ ] Gráficos/rankings (si existen) cargan sin error.
- [ ] Filtros del dashboard funcionan y actualizan los indicadores.
- [ ] Vista de escritorio (1440×900) se ve completa, sin scroll horizontal indebido.
- [ ] Vista móvil (390×844) se ve completa, con navegación por drawer.

## D. Buscar

- [ ] Modelo existente devuelve la ficha completa.
- [ ] SKU existente devuelve la ficha completa.
- [ ] Modelo inexistente responde "no encontrado" (no un error de servidor).
- [ ] Búsqueda masiva (pegar varios Modelos) distingue encontrados de no encontrados.
- [ ] Búsqueda masiva señala duplicados si los hay en la lista pegada.
- [ ] Resultado "no encontrados" se lista aparte, no se mezcla con los encontrados.

## E. Editar

- [ ] Producto real se carga completo en el editor.
- [ ] Modificar una celda Campo/Valor se refleja en la auditoría previa como "MODIFICADO".
- [ ] Borrar una celda se refleja como "BORRADO".
- [ ] Deshacer un cambio (restaurar valor original) antes de generar la auditoría funciona.
- [ ] Una especificación técnica completa (Campo+Valor) se puede agregar.
- [ ] Un Campo con contenido y su Valor vacío se marca como error bloqueante (no se puede continuar a dry-run).
- [ ] Las columnas calculadas (AVANCE/VIGENTE/FT.WEB) se muestran como solo lectura, etiquetadas "CALCULADO AUTOMÁTICAMENTE".

## F. Agregar

- [ ] Pegar un TSV válido (encabezados reconocidos) se parsea correctamente.
- [ ] Pegar un TSV con encabezados desconocidos los señala sin bloquear los reconocidos.
- [ ] Un Modelo nuevo que SÍ existe en ZK_ORDENAMIENTO.xlsx permite continuar.
- [ ] Un Modelo nuevo que NO existe en ZK queda bloqueado (VIGENTE no determinable).
- [ ] Se muestra el Nº ORDEN propuesto (máximo actual + 1).
- [ ] Se muestran AVANCE/VIGENTE/FT.WEB propuestos para el producto nuevo.

## G. Híbrido

- [ ] Una fila clasifica como EXISTENTE (Modelo/SKU ya en BD_PRODUCTOS, sin cambios de contenido relevantes... o con cambios, según corresponda).
- [ ] Una fila clasifica como NUEVO.
- [ ] Una fila clasifica como CONFLICTIVO.
- [ ] Una fila clasifica como DUPLICADO EN LA CARGA (repetida dentro del mismo lote pegado).
- [ ] Una fila clasifica como INVÁLIDO (datos incompletos/incorrectos).
- [ ] Una fila sin cambios reales clasifica como SIN CAMBIOS.

## H. Auditoría

- [ ] Cambios (MODIFICADO) son visibles con valor anterior y nuevo.
- [ ] Borrados (BORRADO) son visibles.
- [ ] Columnas calculadas se muestran, marcadas como tal, no editables.
- [ ] Errores bloqueantes impiden continuar a dry-run.
- [ ] Advertencias no bloqueantes se muestran pero permiten continuar.

## I. Dry-run

- [ ] El dry-run se ejecuta sin error tras una auditoría previa válida.
- [ ] El resultado indica "Temporal verificado: SÍ".
- [ ] El resultado indica "Original modificado: NO".
- [ ] El resultado indica "Reemplazo ejecutado: NO".
- [ ] El historial registra la operación tras ejecutar el dry-run.
- [ ] El estado final mostrado es `REPLACE_DISABLED`.

## J. Historial

- [ ] La operación de dry-run recién ejecutada aparece en el listado.
- [ ] El detalle de la operación se puede abrir.
- [ ] Las transiciones de estado (eventos) son visibles y en orden cronológico.
- [ ] Los cambios por campo (si los hubo) son visibles en el detalle.
- [ ] Errores y advertencias de esa operación (si los hubo) son visibles.

## K. Seguridad

- [ ] No existe ningún botón de "guardar real" habilitado en ninguna pantalla.
- [ ] `POST /api/save/commit` responde `503` (verificable con `/docs` o herramienta HTTP).
- [ ] El hash SHA-256 de `Información de datos técnicos.xlsm` es idéntico antes y después de toda la sesión de prueba.
- [ ] El hash SHA-256 de `ZK_ORDENAMIENTO.xlsx` es idéntico antes y después.
- [ ] Ninguna URL, variable de entorno del frontend ni configuración usada apunta a la ruta de producción (`\\192.168.2.30\...`).

## L. Responsive

- [ ] 390×844 (móvil): navegación, formularios y botones utilizables sin scroll horizontal.
- [ ] 768×1024 (tablet): layout se adapta sin elementos superpuestos.
- [ ] 1440×900 (escritorio): sidebar fija, tabla de productos con `overflow-x` controlado.
- [ ] Ninguna acción crítica (guardar, confirmar, cancelar) queda fuera de la pantalla visible en ningún punto de referencia.
- [ ] El drawer móvil abre y cierra correctamente, sin quedar bloqueando la interacción tras cerrarse.
- [ ] El editor de producto es utilizable en móvil (campos accesibles, teclado no tapa el campo activo de forma permanente).

## Resultado

Fecha de la corrida: ______________  Ejecutado por: ______________

Aprobado / Aprobado con advertencias / Rechazado: ______________

Observaciones:
