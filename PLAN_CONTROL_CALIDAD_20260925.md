# Plan: control de calidad del contenedor sin WhatsApp / Word / Excel (2026-09-25)

Orquestador: sesión auditora. Implementador: bd-mejorada-e2. Autorización de
Jhordy: commit + build + reinicio. Cada tanda: diff al auditor, APROBADO + lista
exacta de archivos, commit, build. Si toca backend, Jhordy corre
DETENER + INICIAR (nunca a mano desde Claude).

## Objetivo

Que calidad revise un contenedor entero desde el visor del packing (d44e86a) y
el informe salga solo, con los mínimos toques. Se eliminan WhatsApp, el PDF
de Google y el Word manual.

## Proceso actual -> reemplazo

| Hoy | Con el sistema |
|---|---|
| Diseño manda la "vista rápida" del packing en PDF (foto del portal si es TOTAL/JADEVER y nuevo; si no, casilla con SKU+descripción+modelo) | Visor tipo Drive del packing, ya desplegado: Referencia vs Llegó, o "sin foto" + SKU/desc/modelo |
| Foto de todo y envío por WhatsApp con "observación sí/no" + SKU | Veredicto de 1 toque en la hoja + foto directa + observación inline (QC-A) |
| Otra persona arma el Word del contenedor | Informe PDF automático + aviso al terminar (QC-B) |

## Tanda QC-A: veredicto en la hoja

- Botones en cada hoja: **✓ Conforme** (1 toque, avanza a la siguiente pendiente) y **⚠ Observación** (inline: chips `OBSERVACIONES_CHIPS` + texto con dictado del teclado + 📷 evidencia).
- 📷 directo en la hoja al grupo que alimenta "Llegó", sin abrir CapturaPanel.
- `observaciones.json` gana `veredicto` (CONFORME | OBSERVACION | ausente = pendiente), `revisado_por` (de la sesión) y `revisado_at` (UTC). Validado en el backend; OBSERVACION exige al menos un chip. Compatible con los archivos viejos.
- Sello en la hoja, "N de M revisados", filtro "Pendientes", miniaturas ✓/⚠.
- El estado de fotos rojo/ámbar/verde sigue aparte.
- Meta de toques: conforme = 1; con observación ≤ 4.

## Tanda QC-B: informe automático

- "Informe" en la barra → GET de solo lectura (require_calidad_o_admin), PDF con la misma librería de `_rearmar_pdf`, sin dependencias nuevas.
- Portada: packing, fecha, revisores, totales. Si quedan pendientes, marcada PARCIAL.
- Contenido: primero las observaciones (SKU, modelo, descripción, referencia vs llegada, chips + texto, evidencia); después una tabla de los conformes y una lista de los pendientes.
- Con 0 pendientes: `notification_service.enviar()` a los administradores.
- Reglas del GET de descarga: contención en BIGDATA_DIR, sin rutas en los errores, nombre saneado, 401 sin sesión, sin 403 para CONTROL_CALIDAD.

## Tanda QC-C (después, requiere validar el bridge): Copilot

CLAUDE.md sección 4: el bridge no está validado de punta a punta en
producción. Recién después de eso:
- Resumen ejecutivo del informe redactado por Copilot a partir de las observaciones.
- Sugerencias de observación comparando la foto de referencia con la de llegada.

Siempre como sugerencia que un humano confirma; nunca un veredicto automático.

## Verificación por tanda

typecheck, tests del feature, pytest de fotos_fuentes/authorization/control_calidad,
y Playwright real a 1280x800, 390x844 y 844x390 con screenshots. Queda
documentado en docs/CAPTURA_FUENTES_EQUIPO.md.

## Pendiente de prueba real

Celular real con el equipo de calidad (MLUIS/QJOSEPH) en un contenedor.
