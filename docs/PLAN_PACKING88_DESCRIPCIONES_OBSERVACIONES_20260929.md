# Plan 2026-09-29: packing 88 -- imagen de nuevos, descripciones a WhatsApp, observaciones

Pedido de Jhordy mirando el packing 88. Sesion orquestadora `bd-mejorada-9f`,
constructora `bd-mejorada-3c`. Estado real de cada tarea: ver
[[BITACORA_CAMBIOS]] y `git log`, no este archivo.

## Tarea A -- imagen de referencia de los modelos nuevos (codigo listo, sin commit)

Problema: en el catalogo del packing, "Referencia" sale solo de SAFARI/AUTOPARTES
por SKU; un modelo nuevo todavia no tiene foto ahi y quedaba "sin foto", aunque
el scrapeo (TOTAL/JADEVER) ya dejo `BASURA_UI/<MODELO>_ALLI/<MODELO>_A.*`.

Solucion: `foto_fuentes_service.foto_referencia` = SAFARI primero, y si no hay,
`_foto_referencia_scrapeo` (reusa `togroup_pipeline_service._encontrar_imagen`,
la misma busqueda exacta MODELO_A que usa Copilot). Share caido = "sin foto",
nunca rompe el catalogo. Test:
`test_referencia_de_un_nuevo_sin_safari_cae_a_la_foto_del_scrapeo`.

## Tarea B -- solicitudes de cambio de descripcion para WhatsApp (codigo listo, sin commit)

Retoma la "Tarea B" decidida antes (ver memoria plan-auditoria-fotos-y-descripcion-wsp).
Flujo: auditoria -> Jhordy revisa el producto fisico y le dice a Copilot el
cambio -> Copilot devuelve `DESCRIPCION:` -> item LISTO con
`descripcion_corregida` (ya existia desde 25af116).

- Tabla `descripcion_solicitudes` en la base auxiliar (sobrevive al lote).
  PENDIENTE -> ENVIADA (boton "Marcar como enviadas") -> APLICADA (sola, cuando
  ZK ya trae la descripcion nueva).
- `descripcion_solicitud_service.py`: `sincronizar` corre en cada `listar`
  (los lotes nunca se borran; ademas levanta las correcciones previas, como
  las del packing 88) -- no toca `copilot_bridge_service`.
- Editar el texto propuesto tambien corrige `descripcion_corregida` del item:
  la ficha TOGroup y el mensaje dicen lo mismo.
- Rutas: `GET/PATCH /api/admin/togroup-pipeline/descripciones[/{id}]`,
  `POST .../descripciones/marcar-enviadas`.
- UI: `DescripcionesWspCard` en Fichas TOGroup (debajo de Copilot), lista
  apta para celular y PC. "Copiar mensaje" solo copia (formato exacto:
  1 SKU en una linea; varios con "de los siguientes SKU:" + `SKU <n> a "<texto>"`).
  Nada de robot de WhatsApp.
- Nunca escribe en ZK ni en el XLSM.

## Tarea C -- chips de observacion + sugerencias en la camara (codigo listo, sin commit)

Chips de la mesa de revision (`OBSERVACIONES_CHIPS` backend +
`fotosFuentes.ts` frontend) pasan a exactamente:
`Accesorio faltante (CCA)`, `Caja Rota (CCA)`, `Cambio de descripción (BIDATA)`,
`Diferencia de Diseño (ID)`. Se quitan "Especificaciones no coinciden" y
"Otro". Se conserva "Detalle (opcional)". Los `observaciones.json` ya
guardados con los nombres viejos no deben romper la lectura.

Camara abierta desde la hoja de revision: sugerencia de fotos encima de la
misma imagen en vivo segun los chips marcados (sin chips: una lista generica),
plegable, sin tapar el disparador, en vertical y apaisado.

Hecho: `_CHIPS_RENOMBRADOS`/`_CHIPS_OBSOLETOS` en `foto_fuentes_service.py`
(lectura traduce los 3 nombres viejos, "Especificaciones no coinciden"/"Otro"
se leen tal cual y al guardar se descartan; nunca se reescribe BIGDATA);
`sugerenciasFotos.ts` + prop opcional `sugerencias` de `CameraCapture`
(`<details>` dentro de la zona de video, cerrado por defecto en apaisado bajo).
