# Operaciones: descargas de contenedores (2026-12-18)

Reemplaza a los Excel del área de operaciones, «CONTROL PACKING 2026 OPERACIONES» (tablero) y su hoja de registro.
Pedido de Jhordy: «control total para el usuario de operaciones» y calidad de datos. Rol `OPERACIONES` (y el
administrador). Relacionado: [[DESCARGA_CONTENEDORES]], [[OT_GARANTIAS]].

## Qué ve y qué hace

| Pantalla | Ruta | Para qué |
|---|---|---|
| Tablero | `/operaciones` | Año, mes, empresa y búsqueda. Cifras: packings, toneladas, cumplimiento, cajas por persona·hora, sobre estadía, sin registro. Toneladas por mes (tocar un mes filtra), productividad por packing, tabla del periodo |
| Agenda | `/operaciones/agenda` | Lo que falta descargar, ordenado por margen hasta el vencimiento de la sobre estadía; «Por confirmar»: lo de los últimos 30 días que ya se habría descargado, con su fecha editable y un botón. «Confirmar los N que Calidad ya fotografió» pone al día todo junto |
| Calidad de datos | `/operaciones/calidad` | Lo que no cuadra entre la hoja del año, GNRL y lo contado; cajas pesadas para planear personas y equipo |
| Registrar descarga | `/operaciones/P2026-108` | Lo de importaciones (se llena solo), el reloj (empezar, pausar, terminar) y el formulario |

Además: Control Packing UL y Buscar productos en lectura, como IMPORTACIONES, y «Mis avisos» para activar los de su
celular (2026-12-19: antes la campana daba error). Hoy solo le llegan «¿Eres tú?» y el aviso de prueba. Sin almacén ni
chats (`ROLES_CHAT_PACKING`). El administrador lo revisa con «Ver como OPERACIONES» (pantalla Usuarios, manual §11).

## De dónde sale cada dato

- **Importaciones (solo lectura):** `descarga_contenedores_service.libro`, la copia del Excel que importa el
  administrador. Hoja del año: empresa, proveedor, contenedores, llegada al Callao, vencimiento (F. VENC), descarga
  prevista, almacén, cajas y kilos. GNRL: líneas, unidades, cajas, kilos (cajas × peso por caja) y marca.
- **Operaciones (base auxiliar, tabla `descargas_operaciones`):** fecha programada (vacía = la de importaciones),
  fecha real, horas, pausas, personas, cuadrilla, cajas contadas y dañadas, precinto, equipo y observaciones. Nunca en
  un Excel.
- **Calidad (solo lectura, `operaciones_service._fechas_calidad`):** el día en que ya tenía fotos del producto
  (carpeta `ALLI`) de 1 de cada 10 modelos. Se busca en lo previsto desde hace 30 días.
- **Calculado (`operaciones_service._fila`, solo en el servidor):** estado (`PENDIENTE`, `EN_CURSO`, `DESCARGADO`,
  `SIN_REGISTRO` = ya pasó la fecha prevista o Calidad ya lo fotografió, y operaciones no lo registró), puntualidad
  frente a la fecha que programó operaciones (antes, a tiempo, fuera de fecha; el Excel llamaba «Recibido» tanto a lo puntual como a lo adelantado),
  sobre estadía (descarga después del vencimiento), horas efectivas (fin − inicio pasada la medianoche, menos pausas)
  y productividad (cajas contadas, o las de importaciones, entre horas y personas).

## Decisiones

- **Calidad corrige a importaciones (2026-12-19, caso P2026-125):** importaciones lo tenía para el 21/12 y Calidad lo
  fotografió el 16/12. No se fotografía lo que no se descargó, así que vale la fecha más temprana de las dos
  (`operaciones_service._estado`). Con los datos reales, 2026 solo difería en el 125. La carpeta del modelo no sirve de
  señal: se crea con solo abrirlo (el P2026-97 se abrió 26 días antes de llegar).
- **Nada se confirma solo:** GTG propone la fecha y operaciones la confirma o la corrige. Hasta hoy, el botón dice «Se
  descargó»; con una fecha futura, «Reprogramar», y el packing vuelve a «Por descargar».
- **Cumplimiento solo con fecha propia:** se mide frente a la que programó operaciones. La de importaciones se corrige
  después de descargar: al confirmar en bloque daría 100 % sin haber medido nada.
- **El reloj usa la hora del servidor** (`operaciones_service.reloj`): empezar pone la fecha y la hora de inicio,
  pausar y seguir suman minutos de pausa, terminar pone la hora de fin. Las horas se corrigen en el formulario.
- **Nada se pisa:** el formulario manda el `actualizado_at` que vio; si otra persona guardó antes, 409
  (`ConflictoError`), se recarga lo último y lo escrito sigue en pantalla. Lo escrito sin guardar se recuerda en el
  equipo (localStorage) aunque se recargue la página.
- **Calidad de datos solo señala** (`operaciones_service._alertas`); se corrige en el Excel de importaciones y se
  vuelve a importar. Errores: cajas o kilos que no cuadran entre la hoja del año y GNRL, más de 30 000 kg por
  contenedor, cajas con decimales, packing sin GNRL, cajas contadas distintas, fecha de descarga sin actualizar
  (posterior a la real o a las fotos de Calidad). Avisos: líneas sin cajas o sin peso
  (normal en repuestos), almacén escrito como número, fechas escritas como texto.
- **Cajas pesadas:** más de 25 kg por caja (referencia RM 375-2008-TR, `CAJA_PESADA_KG`). Solo se informa; no se
  inventa cuántas personas hacen falta.
- **Arreglo de lectura (2026-12-18):** la hoja «2026» trae filas de 2023 a 2025. `_leer_hoja_anio` las guardaba todas
  como P2026 («25-22» se leía como P2026-22 y mezclaba fechas y cajas). Ahora el año sale del número («26-108»). Esto
  también corrige las fechas de importaciones que muestra Control Packing UL en los packings de número bajo.

## Pendiente (preguntas a Jhordy)

- Qué datos escribe de verdad operaciones: los campos sin equivalente en su Excel (pausas, cuadrilla, cajas contadas y
  dañadas, precinto, equipo) son opcionales y se pueden quitar.
- Significado de las columnas K y B de la hoja del año, y si F. VENC es el vencimiento de la sobre estadía.
- Fotos del precinto y del contenedor, aviso diario de lo que vence y chat en los packings: no están, a propósito.
- Los 5 registros de noviembre del Excel de operaciones no se importan: se escriben en el formulario.
