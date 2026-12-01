# Almacén de repuestos (2026-10-22)

Reemplaza los Excel `2026_INVENTARIO_ALMACEN_DE_REPUESTOS.xlsm` e `I_O_ALDIA.xlsm`. Plan de flujo
aprobado: doc "Plan de flujo — Almacén de Repuestos en GTG.BIDATA" (Claude Docs). Todo vive en la base
auxiliar; nunca toca el XLSM ni el ZK (el ZK solo se lee para mostrar modelo y estado por SKU).

## Reglas (las garantiza la base o el servicio, no la interfaz)

| Regla | Dónde |
|---|---|
| Stock = suma del kardex, nunca un número guardado | `almacen_repuestos_service._SALDOS` |
| Kardex y chat inmutables; error = ANULACION o AJUSTE | triggers `repuesto_movimientos_sin_*`, `repuesto_mensajes_sin_*` |
| Código congelado, repuesto nunca se borra (se da de baja) | triggers `repuestos_codigo_congelado`, `repuestos_sin_borrar` |
| Nunca negativo ni por encima de lo reservado | `_verificar_stock`, DESPUÉS de escribir en la misma transacción |
| Salida con referencia TK/OT/PR o nota, motivo de lista cerrada | `referencia()`, `MOTIVOS_SALIDA` |
| Registrar y atender = permiso `ALMACEN_REPUESTOS` | `_exigir_almacen` en cada acción |

## Quién

- Rol nuevo `SOLICITANTE` (técnicos y otras áreas): solo `/almacen*`, su campana y su cuenta. Se crea con
  `crear_usuario.py NOMBRE --rol SOLICITANTE --temporal`.
- `CONTROL_CALIDAD` y `ADMINISTRADOR`: consultan y piden igual que todos.
- `ALMACEN_REPUESTOS` (JSERNA, `OTORGAR_PERMISO_ALMACEN.cmd`): ingresos, salidas, ajustes, anulaciones,
  altas, edición de ficha y atención de solicitudes. Un respaldo se otorga con `permisos_usuario.py`.

## Vistas

- `/almacen` Consulta: buscador (código, SKU, modelo ZK, familia/subfamilia/marca ZK, descripción; sin tildes y
  sin guiones), disponible, «+ Pedir». Sin SKU, la familia sale del modelo del ZK que nombra la descripción
  («P/ ZJ4120»): solo coincidencia exacta y solo si todo lo nombrado da la misma (`_clasificacion`).
  Rediseño 2026-11-25: el pedido es un carrito (− cantidad + en la misma tarjeta, tope = disponible) con barra
  fija «Revisar y enviar».
- Fotos (`_foto`): la del repuesto por su SKU o, si no tiene, la del producto cuyo modelo nombra la
  descripción (misma regla exacta que la familia; dos modelos = sin foto). Se marca como referencia
  (`foto_modelo`: borde punteado + «ref. MODELO»), nunca como foto del repuesto. Qué SKU tienen foto sale de
  un listado de las carpetas de imágenes cada 10 min (`_skus_con_foto`), no de un acceso al disco por repuesto.
- `/almacen/solicitudes[/nueva|/:id]`: pedido con área, motivo y referencia; chat por solicitud (sondeo 5 s); `@USUARIO` en el chat avisa a esa persona y le deja ver y responder esa solicitud (`_mencionar`, tabla `repuesto_menciones`; solo roles de `ROLES_CON_ALMACEN`; al escribir @ la interfaz sugiere `mencionables`)
  con los cambios de estado escritos como EVENTO; bandeja del encargado. La bandeja trae las líneas (con foto)
  y una barra de pasos, para ver lo pedido sin abrir la solicitud.
- `/almacen/io`: el encargado elige qué pasó (Ingreso / Salida / Ajuste / Repuesto nuevo) y carga los
  repuestos como filas de hoja: Enter salta a la siguiente, se pega «código⇥cantidad» copiado del Excel, cada
  fila muestra «saldo → queda». Cada fila se registra por separado; las que fallan quedan con su motivo.
  Tras crear un repuesto, «Registrar su ingreso» lo deja listo en Ingreso. Abajo, kardex general con filtros.
- `/almacen/kardex/:codigo`: foto, saldo/disponible/reservado, trazo del saldo en el tiempo y línea de tiempo
  (entradas / salidas) con anulación.
- `/almacen/hoja` Hoja del almacén (2026-11-28, `HojaPage.tsx`): arriba buscador + ficha del repuesto elegido
  (foto, código, descripción, estante, fila, cantidad); abajo una grilla AG Grid tipo Excel (código,
  descripción, estante, fila, cantidad). La búsqueda filtra la grilla; descripción/estante/fila se guardan al
  salir de la celda o del campo (`editarRepuesto`, con su auditoría de siempre). Cantidad = lo contado: queda
  «±N · por confirmar» (guardado en el navegador, sobrevive a recargas) hasta «Confirmar», que registra la
  diferencia contra el saldo de ESE momento como Ajuste (motivo obligatorio) o Ingreso (no resta). «+ Producto
  con/sin SKU» agrega filas arriba; al confirmar se dan de alta por `POST /repuestos` (sin SKU = siguiente
  100xxx, descripción vacía = la del ZK) y entran con su cantidad. Escribe solo quien tiene `ALMACEN_REPUESTOS`;
  sin backend nuevo. No pega bloques de varias celdas ni tiene columna de unidad (alta en UND).

Estados: ENVIADA → APROBADA (reserva) | RECHAZADA | CANCELADA; APROBADA → ENTREGADA (genera las SALIDAS) |
RECHAZADA | CANCELADA; ENTREGADA admite DEVOLUCION (ingreso ligado a la solicitud). Avisos: in-app + push a
la otra parte (`notificar_usuario` + `push_a_usuario` tras confirmar la transacción).

## Sistema de Garantías (TK/OT), solo lectura (2026-11-25)

La solicitud con referencia TK u OT muestra esa ficha tal como está en el sistema de Garantías de la LAN (al
escribir el número en «Nueva solicitud» y en el detalle de la solicitud): estado, técnico, TK/OT ligada,
SKU · producto · marca, problema, solución y los repuestos ya cargados en la OT. Si no existe, un aviso que no
bloquea («Revisa el número»).

- `garantias_service.py` + `GET /api/almacen/garantias/{TK|OT}/{numero}`. El sistema no tiene API: se leen las
  páginas de detalle (`OrdenTrabajoV.php`, `modificar.php`) con un usuario propio. Solo GET; el único POST es el
  inicio de sesión. La página del TK es de edición: se lee, nunca se envía.
- Nunca devuelve datos del cliente: solo los campos de `_CAMPOS`.
- Apagado por defecto: `GARANTIAS_URL` vacío. Caído, lento (5 s) o sin sesión → `disponible=false` y la pantalla
  no muestra nada; la solicitud funciona igual. Cada número se guarda 1 minuto.
- Para encenderlo: crear en Garantías un usuario que solo pueda ver, y en el `.env` del servidor poner
  `GARANTIAS_URL` (hasta `/garantias`), `GARANTIAS_USUARIO` y `GARANTIAS_PASSWORD`; reiniciar el backend.
- Sus códigos de repuesto no son los del almacén (no se cruzan) y la OT casi nunca registra repuestos: la salida
  del almacén con esa OT sigue siendo el dato real.

## Guía de repuestos (2026-12-01)

`/almacen/guia` (menú Repuestos): reemplaza la «GUIA DE REPUESTOS» que el almacén llenaba a mano. Solo quien
tiene `ALMACEN_REPUESTOS` (JSERNA); nada se guarda ni se escribe en el kardex.

- Filas: cada SALIDA vigente (sin anular) del periodo, en orden de fecha (`almacen.guia`). La referencia es la
  del movimiento o, si se registró como NOTA, el TK/OT/PR escrito en la nota («TK7711», `_REF_EN_NOTA`).
  Motivo GARANTIA sale como «Reparacion por Garantia» (`MOTIVO_GUIA`); los demás tal cual. SALIDA fija
  «Almacen Repuesto»; A SOLICITUD = solicitante del movimiento; NOTA va en la columna M sin título.
- Repuestos sin SKU (códigos 100xxx) quedan fuera por defecto; «Incluir repuestos sin SKU» los suma (pedido de
  Jhordy, se recuerda en el navegador).
- RUC/DNI, razón social y técnico: de Garantías con el usuario de QUIEN exporta (el mismo guardado cifrado de
  «OT en Garantías», `ot_packing_service.credencial`), de a 8 referencias por pedido
  (`POST /api/almacen/guia/garantias`, `garantias_service.clientes`). TK → `modificar.php` (sin técnico toma el
  de su OT), OT → `OrdenTrabajoV.php`, PR → `proformaV.php`. Solo GET de detalle. Es la excepción deliberada a
  «nunca devuelve datos del cliente»: lo lee con su propio acceso a Garantías y no queda guardado en GTG.
- Técnico: casi todas las OT dicen «Sin Tecnico»; el campo «Técnico si Garantías no lo tiene» (se recuerda en el
  navegador) llena los vacíos.
- Excel (`POST /api/almacen/guia/excel`, `almacen.excel_guia`): plantilla tal cual (encabezado dorado, columna
  TK amarilla en negrita, bordes, anchos, fecha `mm-dd-yy`; TK como número, OT/PR con prefijo). Una fila
  desmarcada en la pantalla no sale en el Excel. Un texto que empiece con «=» se escribe como texto, nunca
  como fórmula. Las DEVOLUCIONES no restan (la guía es de salidas).
- Garantías apagado (`GARANTIAS_CLAVE_CIFRADO` o `GARANTIAS_URL` vacíos): la guía sale igual, sin cliente.

## Decisiones por defecto (sección 9 del plan; se cambian en una constante)

1. Stock base = físico del archivo 2026 a la fecha de corte (`--fecha-corte`, por defecto 2026-01-01);
   movimientos de I_O_ALDIA. Las 2 salidas que solo están en el archivo 2026 no se cargan.
2. Personal fuera del área: rol `SOLICITANTE`.
3. PR (proforma) es referencia válida (`REF_TIPOS`; por área en `REFERENCIAS_POR_AREA`).
4. Motivos: `MOTIVOS_SALIDA` (incluye CONSUMO TALLER y VENTA). El historial con motivo libre queda como
   "SIN MOTIVO" y el texto original en la nota.
5. Reserva al aprobar (disponible = saldo − aprobado sin entregar).
6. Hoja2 (FALTA/AUMENTA) no se carga; si hace falta, AJUSTE desde I/O.
7. Ubicaciones "V"/"OT" se guardan tal cual (texto).
8. Sin SKU con SKU en ZK: no se convierten solos (el código congelado no cambia).
9. Respaldo de JSERNA: a quien se le otorgue `ALMACEN_REPUESTOS`.
10. Ventas: mismo flujo, motivo VENTA / VENTA NACIONAL / PROFORMA.

## Carga inicial

`CARGAR_ALMACEN_REPUESTOS.cmd` (lee `REPUESTOS_MIGRACION\`): ensayo sobre una copia de la base, informe de
omitidos y bloqueantes, contraste con `STOCK_CALCULADO` del Excel de errores; carga real solo sin
bloqueantes, una sola vez y con la palabra CONFIRMAR. Lógica en `almacen_repuestos_migracion.py`. Los IDs
sin SKU de I_O_ALDIA se traducen con `MAPEO_ID_SIN_SKU` (CONFIRMA = SI, o confianza ALTA sin un NO).

Correcciones sin tocar los Excel originales: hoja `CORRECCIONES` (TABLA, FILA, CAMPO, VALOR, MOTIVO; FILA
`NUEVA:<n>` agrega una fila, CAMPO `_DESCARTAR` la omite, `CODIGO_DESTINO` fija el repuesto de un movimiento).
Si existe `ERRORES_MIGRACION_REPUESTOS_RESUELTO.xlsx`, manda sobre el generado.

Resuelto el 2026-10-22 (162 correcciones): 'SSS' = SKU 23206 (misma fila en I_O); 103 descripciones #N/A
desde TOTAL_ZK; duplicados 23144 y 21331 sumados; 4 SKU con el físico 2026 ya descontado usan el físico de
I_O (eso quitaba el negativo de 23134); 5 filas sin SKU sin descripción recuperadas por ubicación y cantidad;
4 repuestos de I_O ausentes en 2026 creados (100674-100677) y 2 SKU de ZK que salieron sin estar en el
catálogo (19637, 28238); años 2025 tipeados. Ensayo: 1.925 repuestos, 173 salidas, 13 ingresos, 0
bloqueantes. La hoja `RECONTAR` lista 21 repuestos para verificar en el estante al arrancar.

## Pendiente (fase 4 del plan)

Alertas de stock mínimo. (Exportar por periodo: Guía de repuestos, arriba.)
