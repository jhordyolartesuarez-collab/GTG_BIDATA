# Excel DESCARGA CONTENEDORES (2026-11-03)

Archivo de importaciones: el mismo que arma los packings (`packings.source_excel` del
`config.json` del pipeline TOGroup). Servicio: `backend/app/services/descarga_contenedores_service.py`.

## Lectura (calidad)
- **GNRL** (una fila por modelo y packing): en la hoja de revisión de cada modelo,
  "Importaciones: cantidad · cajas de CxC · L×A×H · kg/und · kg/caja" (cantidades sumadas si
  el modelo se repite en el packing).
- **Hojas de año** ("2026", "2027"...; `26-104` = P2026-104): tarjeta plegable "Datos de
  importaciones" del packing (llegada Callao, disponible, vence, descarga, DUA, factura,
  cajas, kilos) y columnas "Llegada Callao" / "Descarga imp." del tablero. Fechas
  referenciales: las lleva importaciones.
- "Modelos fuera del Excel": carpetas con fotos del packing cuyo modelo ya no figura en GNRL.
  No existe un veredicto "no llegó", así que "en el Excel pero no llegó" no se calcula.

## Escritura con nuestros datos (pedido de Jhordy)
- Columnas por **encabezado** (hoy G, J, K, L, P de GNRL): DESCRIPCION = la de la base de
  productos (solo modelos que existen en ella); LARGO/ANCHO/ALTO y PESO XUND/V = lo que midió
  calidad. O (peso por caja) y M (CxC) siguen siendo de la caja master. Nada más se toca.
- Las medidas son **por modelo** (tabla `medidas_modelo`, la más nueva gana): una medida tomada
  en un packing corrige todas las filas de ese modelo y se propone en los packings siguientes.
- Importaciones reenvía el archivo con datos de la caja master: al detectar otra versión
  (mtime/tamaño) y tras cada "Guardar medidas" se vuelve a corregir solo, en segundo plano.
- Seguridad: no escribe si Excel lo tiene abierto (se prueba abriéndolo para escritura; el
  `~$archivo` no sirve, había uno olvidado de mayo), respaldo en `_respaldos_gtg/` junto al
  archivo (últimos 10), edita el XML de la hoja (openpyxl borraría el formato condicional),
  nunca pisa una celda con fórmula, verifica el temporal antes de `os.replace`, marca
  `fullCalcOnLoad` para que Excel recalcule. Estado y botón "Aplicar ahora" (admin) en el tablero.
- Límite conocido: vaciar una medida no limpia el Excel (queda lo último escrito).
