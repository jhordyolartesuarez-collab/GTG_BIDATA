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
- **Recolector** (dentro de GTG.BIDATA): en la tarjeta, "Modelos a recolectar" + **Recolectar**.
  `repuestos_total_recolector.py` abre con Selenium un Chrome con perfil DEDICADO
  (`REPUESTOS_CHROME_PROFILE_DIR`, por defecto `data/repuestos_chrome_profile`, visible en la PC servidor), con
  una pestaña de AMS y otra de togroup, e inyecta las funciones de `repuestos_total_dom.js`. Solo lee. Corre en
  segundo plano (estado en memoria: un reinicio del backend lo pierde); la tarjeta consulta el avance y
  "Pasar N fila(s) a la lista" llena el cuadro de filas. Login manual una sola vez en esa ventana: si AMS o
  togroup piden sesión se corta toda la recolección con ese motivo. Endpoints: `POST|GET
  /repuestos-total/recolectar`, `POST /repuestos-total/recolectar/parar`.
- **Estado del recolector: probado solo con un navegador falso; los selectores reales de AMS y togroup NO se
  validaron en vivo.** Primera prueba: un solo modelo conocido (p. ej. `TWLC1256-SP-55`) y comparar con PACKING
  86 TOTAL. Ante un fallo el backend deja en el log (`repuestos-recolector: ... pagina=`) el diagnóstico de la
  página (sin valores editables ni contraseñas) para ajustar los selectores. Supuestos a confirmar: orden de
  los 5 campos de AMS (N.º de parte, Nombre, Unidad, Peso neto, Fácil de dañar), peso en kg, y que togroup abre
  el producto con `window.open`.

## Salidas
- Por ficha: 3 textos + advertencias (sin compatibles en togroup, peso 0 -> "No especificado",
  equipo/modelo que no aparece en el modal). Estado REVISAR solo si un texto sale del rango o no se
  identifica la pieza.
- TSV para pegar: Modelo, Aplicación, Recomendaciones, Observaciones y Campo/Valor en pares.

## Pruebas
`backend/tests/test_repuestos_total_service.py`, pruebas nuevas al final de
`backend/tests/test_togroup_pipeline_api.py`, `frontend/.../RepuestosTotalCard.test.tsx`.
Recolector: `backend/tests/test_repuestos_total_recolector.py` (navegador falso).
