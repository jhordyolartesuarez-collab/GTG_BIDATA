# Ficha de repuestos TOTAL (2026-09-30)

Tarjeta "Repuestos TOTAL" dentro de FICHAS TOGROUP (`RepuestosTotalCard.tsx`). Genera, para repuestos
TOTAL, los textos Aplicación / Recomendaciones / Observaciones (61-79 palabras cada uno) y los pares
Campo/Valor, con el mismo algoritmo con que se llenó la hoja PACKING 86 TOTAL de AVANCE_OLSU_P2026.

## Alcance y reglas
- Sin estado: `POST /api/admin/togroup-pipeline/repuestos-total/generar` (solo administrador). No crea lote,
  no usa Copilot, no lee ni escribe XLSM/ZK ni la base auxiliar. El resultado se copia y se pega en el Excel
  del packing (no se escribe nada en producción desde aquí).
- Servicio puro: `backend/app/services/repuestos_total_service.py`. Determinista; nunca inventa un dato:
  una fila con datos faltantes/incoherentes se rechaza con su motivo, no se completa.

## Entrada (pegar desde Excel, 8 columnas separadas por tabulación)
Modelo | Descripción (`PIEZA P/EQUIPO CÓDIGO`) | N.º de parte (AMS) | Unidad | Peso en kg (AMS) |
Fácil de dañar (Yes/No) | Equipo (`CÓDIGO;Nombre`, como sale en AMS) | Compatibles (texto del modal
"Compatible" de togroup; vacío si no está en togroup).
Las celdas entrecomilladas con saltos de línea (como las copia Excel) se leen bien. Un valor que empieza por
`= + - @` se rechaza (Excel lo tomaría como fórmula).

## Fuentes de los datos y recolector
- AMS (Part Infos): n.º de parte, unidad, peso (kg), fácil de dañar, equipo.
- togroup (`web.togroup.com/part`, modal "Compatible"): números de repuesto y códigos de equipo.
- **Descripción**: si la columna va vacía, el backend la toma de TOTAL_ZK por Modelo (solo lectura, vía
  `zk_consulta_service`; nunca elige entre filas ambiguas ni hace coincidencias aproximadas; si ZK no se puede
  leer, esa fila pide pegar la descripción).
- **Recolector**: extensión de Chrome en `extensions/recolector-repuestos-total/` (ver su README). Con la sesión
  del usuario recorre AMS y togroup por cada modelo y entrega las 8 columnas listas para pegar. Solo lee; no
  toca tokens ni escribe en AMS/togroup; el backend no la llama (se pega a mano) porque AMS/togroup exigen
  sesión y CORS impide consultarlas desde el servidor.
- **Estado del recolector: escrito y probado contra DOM/`chrome.*` simulados; los selectores reales de AMS y
  togroup NO se validaron en vivo.** Hace falta una primera prueba con un modelo conocido (README, sección
  "Primera prueba"); el botón «Diagnóstico de páginas» da lo necesario para ajustar `lib/dom.js`.

## Salidas
- Por ficha: 3 textos + advertencias (sin compatibles en togroup, peso 0 -> "No especificado",
  equipo/modelo que no aparece en el modal). Estado REVISAR solo si un texto sale del rango o no se
  identifica la pieza.
- TSV para pegar: Modelo, Aplicación, Recomendaciones, Observaciones y Campo/Valor en pares.

## Pruebas
`backend/tests/test_repuestos_total_service.py`, pruebas nuevas al final de
`backend/tests/test_togroup_pipeline_api.py`, `frontend/.../RepuestosTotalCard.test.tsx`.
Recolector: `cd extensions/recolector-repuestos-total && npm install && npm test`.
