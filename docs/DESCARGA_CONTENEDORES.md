# Excel DESCARGA CONTENEDORES (2026-11-03)

Archivo de importaciones. Servicio: `backend/app/services/descarga_contenedores_service.py`.

## Importar (deja de depender del archivo de la PC)
- Tarjeta «Archivo de packings» (`ArchivoPackings`, administrador), en Control Packing UL y en Fichas TOGroup por
  packing -> «Subir Excel», tambien desde el celular (2026-12-19; antes, un boton en el tablero): se sube el `.xlsx` desde cualquier
  dispositivo. El servidor lo valida con el mismo lector de la lista de modelos (si no lo
  entiende, no se importa), guarda su copia en `DATA_DIR/importaciones/` (ultimas 10, ignorada
  por git: son datos de la empresa) y apunta ahi `packings.source_excel` del config del pipeline.
- Desde entonces TODO lo que lee packings usa esa copia: lista de modelos del visor y de Fichas
  TOGroup, tablero, datos de importaciones (y el script externo de TOGroup, que lee el mismo
  config). El archivo de importaciones nunca se vuelve a leer ni se escribe. Antes de la primera
  importacion sigue leyendose el de siempre.
- Cada importacion queda en `importaciones_excel` (quien, cuando, resumen) con lo que cambio por
  packing respecto de la anterior: modelos que entran, salen y cuya cantidad cambio. Se ve en el
  tablero y en la tarjeta del packing.

- **La columna NEW sin titulo** (2026-12-19, pedido de Jhordy; antes habia que escribir NEW en X4): `columna_new` la
  reconoce por su contenido, la unica columna sin titulo que casi solo dice NEW (comprobado: 5689 de 5689 celdas). El
  archivo no se modifica. Si no hay ninguna o hay dos, no se adivina: la subida avisa que no trae NEW. La usan los dos
  lectores, `_leer_gnrl` y `_leer_filas_packing_cacheado`.

## Lo que ve calidad (y, en solo lectura, el rol IMPORTACIONES)
- GNRL: en la hoja de revision de cada modelo, "Importaciones: cantidad · cajas de CxC · L×A×H ·
  kg/und · kg/caja" (cantidades sumadas si el modelo se repite en el packing).
- Hojas de año ("2026", "2027"...; `26-104` = P2026-104): tarjeta "Datos de importaciones" del
  packing (llegada Callao, disponible, vence, descarga, DUA, factura, cajas, kilos) y columnas
  "Llegada Callao" / "Descarga imp." del tablero. Fechas referenciales: las lleva importaciones.
- Modelos con fotos que ya no figuran en GNRL. No existe un veredicto "no llego", asi que "en el
  Excel pero no llego" no se calcula.

## Nuestros datos (nunca se escriben en su Excel)
- Medidas por modelo (tabla `medidas_modelo`, la mas nueva gana): una medida tomada en un
  packing se propone en los siguientes (calidad la confirma al guardar).
- "Descargar GNRL corregido" (todo, o un packing desde su tarjeta): Excel generado con la
  descripcion de la base de productos y lo medido por calidad (L/A/H, peso por unidad) encima de
  lo de importaciones, con columnas MEDIDO EN / MEDIDO POR. M (CxC) y O (peso por caja) quedan
  los de importaciones (caja master).
- Limite conocido: vaciar una medida solo borra el indice si venia de esa misma captura.
