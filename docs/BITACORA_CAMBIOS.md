# Bitacora de cambios

Una linea por cambio, la mas reciente arriba. Detalle en el commit.

| Fecha | Commit | Cambio | Desplegado | Pendiente |
|---|---|---|---|---|
| 2026-09-30 | 49b3eab | Fichas TOGroup: tarjeta Repuestos TOTAL (RepuestosTotalCard + POST /api/admin/togroup-pipeline/repuestos-total/generar + repuestos_total_service puro): arma textos 61-79 palabras y Campo/Valor para pegar en el Excel del packing. Detalle en docs/REPUESTOS_TOTAL_FICHA.md | PARCIAL (backend reiniciado 2026-09-30; falta npm run build) | recolector de AMS/Compatible (extension Chrome) y precarga Modelo/Descripcion desde ZK |
| 2026-09-30 | a832557 | Ficha: al guardar se quita un apostrofo inicial ("'10 A" -> "10 A"), truco de Excel que desde el sistema quedaba como caracter real (validador en AuditPreviewRequest; caso real U3905) | SI (backend reiniciado 2026-09-30) | reguardar U3905 desde la ficha |
| 2026-09-29 | c71acf9 | Mesa de revision: chips de observacion pasan a 4 fijos (Accesorio faltante (CCA), Caja Rota (CCA), Cambio de descripcion (BIDATA), Diferencia de Diseno (ID)); observaciones.json viejos se leen traducidos sin reescribirse ("Especificaciones no coinciden" y "Otro" se descartan al guardar, a pedido de Jhordy); camara abierta desde la hoja muestra fotos sugeridas plegables segun los chips | SI (bundle index-hm8mhXHP.js; backend reiniciado 2026-09-29 20:58) | probar en celular vertical y apaisado |
| 2026-09-29 | 6d2e79d | Packing 88: foto de referencia de modelos nuevos cae al scrapeo (BASURA_UI/<MODELO>_ALLI) + solicitudes de cambio de descripcion para WhatsApp (tabla descripcion_solicitudes, tarjeta "Copiar mensaje" / "Marcar como enviadas" en Fichas TOGroup) | SI (bundle index-hm8mhXHP.js; backend reiniciado 2026-09-29 20:58) | probar con el packing 88 real |
| 2026-09-29 | (este) | ARRANCAR_GTG.cmd ya no abre el navegador al arrancar | SI (efecto en el proximo arranque) | - |
| 2026-09-29 | 1445983 | Copilot: la PRIMERA auditoria de un item con fotos del equipo (BIGDATA con ESPEC o ALLI) se responde sola en la misma conversacion, con marcador [AUTO-FOTOS]; segunda auditoria siempre al humano; setting TOGROUP_AUTO_AUDITORIA_FOTOS (apagado). UI: etiqueta "Respondida automaticamente (fotos)" | SI (bundle index-mhayCfXM.js; backend reiniciado 2026-09-29 11:08 con TOGROUP_AUTO_AUDITORIA_FOTOS=true) | probar contra Copilot real con un lote chico |
| 2026-09-29 | 488498c | Fichas TOGroup: tarjetas de producto desplegables (vista <2000px, campos dentro de <details>; error/acciones/auditoria siempre visibles) | SI (bundle index-DbbGHBZH.js) | - |
