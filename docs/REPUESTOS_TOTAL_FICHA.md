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
- **Estado del recolector: validado en vivo el 2026-09-30** con `TWLC1256-SP-55` (Campo/Valor idénticos a PACKING
  86 TOTAL). Hallazgos de esa prueba, ya corregidos: AMS en español («Información De Repuestos», «Buscar»,
  `pzas`/`Si`); AMS trae campos de contraseña OCULTOS con sesión iniciada (el login se detecta solo con visibles);
  el clic en Buscar va diferido 300 ms (si no, React busca con el valor anterior); buscar el repuesto en togroup
  lista su EQUIPO (se entra al código de equipo de AMS); en la página del equipo los campos de las filas son
  CANTIDADES DE PEDIDO (el buscador es el campo junto a «Buscar», nunca uno dentro de `.r-table-row`); la lista
  de partes es virtual (solo "está" con la fila exacta, "no está" solo con la lista filtrada vacía). Ante un
  fallo el backend deja en el log (`repuestos-recolector: ... pagina=`) el diagnóstico de la página.
- **Por API (2026-11-26)**: AMS se consulta a `fittingInfo` (la API que llama su página, con el token de esa
  pestaña; `amsApi` en el JS) y los compatibles se leen de la respuesta `find*PartsList` que la página del equipo
  ya recibió (registro de red de Chrome, `goog:loggingPrefs`), sin el buscador virtual ni el modal. El paso de la
  lista de togroup (clic al equipo de AMS) sigue igual. Reglas comprobadas en vivo con 4 repuestos: `unit` 1 = pcs y
  `isEasyDamage` 1 = Yes (la ficha trata pcs = pzas y Yes = Si), el modal es `shareparts` en su orden, y sin
  «Compatible» cuando `shareparts` es solo el propio repuesto. Todo lo demás (`SinApi`: otro código, filas
  distintas, sin token, un Chrome abierto antes de este cambio) sigue por la página, como antes.

## Envío a Copilot desde el lote (2026-11-03)
Con el interruptor "Mandar repuestos (-SP-) a Copilot" del lote, `_preparar_repuestos` corre el recolector y le
pasa a Copilot los DATOS del repuesto (`repuestos_total_service.datos_para_copilot`: pieza, equipo, compatibles,
número de parte, similares, fácil de dañar, unidad, peso), ya NO los textos de la plantilla fija de esta tarjeta.
Copilot redacta la ficha con su propia plantilla editable, "Plantilla de prompt de repuestos (-SP-)" en FICHAS
TOGROUP (tabla `togroup_prompt_repuestos_template`, texto por defecto `TEMPLATE_REPUESTOS` en
`togroup_prompt_templates.py`). No es una versión nueva: un -SP- preparado con `version="custom"` toma esa
plantilla en vez de la general (`construir_prompt_determinista`), así la cola y su barrera no cambian. Mismo
contrato de salida (AUDITORIA o seis etiquetas, ACCESORIOS y EMPAQUE = NO APLICA). La tarjeta suelta de esta
página sigue igual (plantilla fija, copiar y pegar).

## Salidas
- Por ficha: 3 textos + advertencias (sin compatibles en togroup, peso 0 -> "No especificado",
  equipo/modelo que no aparece en el modal). Estado REVISAR solo si un texto sale del rango o no se
  identifica la pieza.
- TSV para pegar: Modelo, Aplicación, Recomendaciones, Observaciones y Campo/Valor en pares.

## Pruebas
`backend/tests/test_repuestos_total_service.py`, pruebas nuevas al final de
`backend/tests/test_togroup_pipeline_api.py`, `frontend/.../RepuestosTotalCard.test.tsx`.
Recolector: `backend/tests/test_repuestos_total_recolector.py` (navegador falso).
