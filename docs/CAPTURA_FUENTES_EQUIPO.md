# Captura de fuentes por el equipo (MAN / ESPEC / ALLI)

Especificacion acordada con el usuario el 2026-09-22. Extiende la base ya
commiteada en `2c0a0ef` (`/fotos-fuentes`, `foto_fuentes_service.py`), no la
reemplaza desde cero. Relacionado: [[INDEX]].

## Decisiones del usuario

- **Identificacion**: modelo o SKU escrito a mano, o elegido de una lista.
  Siempre hay SKU. Un modelo no se repite entre marcas. Foto de caja con
  deteccion automatica: DESCARTADO (no hay OCR, ver abajo).
- **Dos modos de captura**:
  - *Por packing*: lista de modelos NEW del packing (reusar
    `togroup_pipeline_service.resolver_modelos_packing`, fuente
    `DESCARGA CONTENEDORES.xlsx`). Se usa cuando llega un contenedor.
    Varios dispositivos pueden trabajar a la vez sobre el mismo modelo.
  - *Independiente*: productos sueltos. Al elegir un modelo se **bloquea**
    la subida de fuentes desde otros dispositivos.
- **Cada packing es una fuente nueva**: el mismo modelo en P2026-1 y luego
  en P2026-4 son dos capturas distintas, cada una en su carpeta. **A
  Copilot se envia siempre la ultima captura.**
- **Flujo**: identificar -> fotos -> subir. Estilo WhatsApp, un paso mas
  literal desde la Fase 4: el servidor ES la bandeja, no el cliente. Un chip
  de grupo activo (Manual, Especificaciones, Producto) decide a que fuente
  va cada foto (camara o galeria) apenas entra -- se sube EN EL MOMENTO, sin
  boton "Subir" ni bloqueo de "fotos sin grupo". Tambien se pueden adjuntar
  PDF e imagenes existentes. La categoria ESPEC y el grupo de una foto YA
  SUBIDA se pueden cambiar despues (nunca antes de subir). En modo
  independiente, "Terminar" libera el candado y cierra -- ya no re-sube
  nada, solo espera a que la cola termine.
  **Revisado en Fase 3**: "Subir" dejo de cerrar la pantalla. **Revisado en
  Fase 4**: "Subir" desaparecio del todo (ver arriba); el packing pasa de
  buscador a espacio de trabajo persistente (estado en la URL + ultimo
  packing en localStorage), con una grilla de tarjetas (contador MAN/ESPEC/
  ALLI por tarjeta) en vez de una lista de botones.
- **Manual (MAN)**: opcional, todas las paginas, una foto por pagina.
  Salida: un PDF. Se conservan las fotos originales. Opcion de **importar
  un PDF** conseguido por otro lado. Correccion de perspectiva, rotacion,
  brillo y bordes **en vivo con la camara abierta, como un escaner**.
- **Especificaciones (ESPEC)**: cualquier fuente tecnica visible (placa,
  sticker, etiqueta de caja, tabla impresa, grabado, accesorios,
  advertencias). Con clasificacion. Hay productos sin nada de eso (ej. un
  trapo): ahi la ficha sale de lo visual y de medidas.
- **Producto (ALLI)**: solo para que Copilot identifique el producto, no
  son imagenes comerciales. Sin quitar fondo, sin deteccion de borrosas.
  **La primera foto es la del producto completo.**
- **Sin OCR local**: el equipo no da. Copilot razona sobre las 3 fuentes.
- **Todo envio a Copilot de varias imagenes va en PDF.**
- **Almacenamiento**: `C:\Users\Intel\Documents\BD_MEJORADA\BIGDATA`.

## Defaults que tomo el orquestador (el usuario no los contesto)

Cambiar solo si el usuario lo pide.

1. Dispositivos: todos (la app ya es web/PWA responsive).
2. Si el modelo ya existe en la BD productiva: se permite capturar igual,
   con aviso "ya existe en BD" (capturar fuentes no escribe el XLSM).
3. Datos contradictorios entre fotos: se reusa la auditoria existente de
   TOGroup (`togroup_item_audits`) -- no se inventa otro mecanismo.
4. ALLI: sin fotos minimas obligatorias; solo la regla "la primera es el
   producto completo".
5. Sin deteccion de pagina borrosa: el escaner en vivo cubre el caso.
6. ESPEC sin fuente fisica: una casilla "Sin placa/etiqueta" + fotos con
   cinta metrica (clasificacion MEDIDAS) + nota de texto libre corta. Esa
   nota va al prompt de Copilot.
7. "Ultima captura" = la creada mas recientemente, sea de packing o
   independiente.
8. Candado de modo independiente: por modelo, dueño = dispositivo. Se
   libera al Terminar o desde el mismo dispositivo; un admin puede
   liberarlo. Sin TTL. Es un cuarto candado, distinto de los tres de
   CLAUDE.md sec. 1. **Revisado en Fase 3** (prueba real, 2026-09-22): tomar
   el candado sin uno activo continua por defecto la ULTIMA captura
   independiente del modelo si ya existe una -- crear una carpeta nueva
   exige el boton explicito "Empezar captura nueva". Antes (Fase 1) cada
   toma sin candado activo generaba carpeta nueva siempre; eso hacia
   parecer que "se perdia todo" al retomar un modelo ya empezado.

## Estructura en disco

```
BIGDATA/
  PACKING/P2026-1/<MODELO>/{MAN,ESPEC,ALLI}/...
  PACKING/P2026-4/<MODELO>/{MAN,ESPEC,ALLI}/...
  INDEPENDIENTE/<MODELO>/<AAAAMMDD-HHMMSS>/{MAN,ESPEC,ALLI}/...
```

Cada grupo: `originales/` (fotos crudas) + el PDF unido
(`<MODELO>_MAN.pdf`, `<MODELO>_ESPEC.pdf`, `<MODELO>_ALLI.pdf`). ESPEC guarda
la clasificacion de cada foto en un `.json` pequeño junto a las fotos. Cada
captura (packing o independiente) guarda ademas, en su raiz,
`observaciones.json` (chips fijos + nota corta de la mesa de revision de
calidad, Fase 5).

## Fases

- **Fase 1** (sin dependencias nuevas): estructura BIGDATA, dos modos
  (lista de packing + independiente), candado independiente, bandeja
  estilo WhatsApp con asignacion por grupo, importar PDF de manual,
  clasificacion ESPEC + "sin placa" + nota, ALLI como PDF, y que
  `construir_fuentes`/el bridge tomen la ultima captura de BIGDATA.
- **Fase 2**: escaner en vivo en el navegador (bordes, perspectiva,
  brillo) para MAN y ESPEC. Unica fase que justifica una dependencia nueva.
- **Fase 3**: fixes de la primera prueba real en celular (Permissions-Policy
  de camara, SKU crudo como modelo, catalogo de packing en grilla en vez de
  lista, reordenar fotos, vista previa).
- **Fase 4** (2026-09-22): el packing como espacio de trabajo persistente
  (URL + localStorage, ver "Flujo" arriba) y el servidor como bandeja
  (subida inmediata al grupo activo, cola cliente con reintento visible,
  `mover_a_grupo` y categoria ESPEC editables despues de subir, contadores
  por tarjeta). Tambien: `orientation: 'any'` del manifest PWA sacado
  (ignoraba el bloqueo de rotacion del sistema en Android).
- **Fase 5** (2026-09-22), dos tandas:
  - **Tanda A -- el escaner nunca funciono de verdad.** La Fase 2 se habia
    dado por arreglada sin cargarla nunca en un navegador real -- la leccion
    de esta tanda es esa: "typecheck pasa" y "el test unitario pasa" no
    prueban que algo cargue en un navegador de verdad. Cargarlo mostro dos
    bugs reales: `cargarCv()` llamaba `mod.default()` tratando el export por
    defecto como una factory, cuando en realidad `mod.default` YA ES la
    promesa que esa factory devuelve (el UMD de @techstark/opencv-js hace
    `module.exports = factory()`); y aunque se esperara bien esa promesa, el
    runtime de embind hace `eval()` real, que la CSP de la app bloquea a
    proposito (`script-src 'self' 'wasm-unsafe-eval'`, sin `'unsafe-eval'`).
    Solucion: todo lo que toca OpenCV.js corre en un Web Worker de modulo
    propio (`scannerWorker.ts`, comunicado con `CameraCapture.tsx` via
    `ImageData` por `postMessage`), servido como un chunk con nombre
    determinista (`assets/scanner-worker-[hash].js`) al que
    `security_headers.py` le da una CSP propia con `'unsafe-eval'` -- SOLO a
    esa respuesta, nunca al resto de la app. De paso: el chunk de OpenCV.js
    (~15.5MB) se sirve comprimido con `GZipMiddleware`, pero envolviendo
    UNICAMENTE el mount de `/assets` (nunca `app` entero), para que sea
    imposible que toque la ruta SSE real de la API. Script de verificacion
    repetible: `frontend/scripts/verificar_escaner_worker.mjs`.
  - **Tanda B -- el catalogo de packing como mesa de revision de calidad.**
    Reemplaza al grupo de WhatsApp que hoy usa el equipo: cada tarjeta
    muestra dos fotos lado a lado, "Referencia" (la imagen de portal,
    siempre) y "Llego" (la primera foto ALLI de la captura de ESE packing
    puntual, nunca la ultima captura global -- a proposito distinto del
    campo `man`/`espec`/`alli` de Fase 4, que sigue siendo de la ultima
    captura). Borde de color por estado (rojo/verde/ambar), calculado en el
    servidor sobre esa misma captura puntual. El equipo de calidad marca
    chips fijos + una nota corta (`observaciones.json`) al comparar -- van
    al prompt de Copilot como una linea aparte de las especificaciones,
    SOLO en las plantillas v3 y "custom" (v1/v2 quedan intactas a
    proposito).
- **Fase 6** (2026-09-23), fluidez -- medida por la orquestadora contra
  BIGDATA real (fotos de 3000x4000, 1.76MB) sobre una COPIA temporal, nunca
  la real (`backend/scripts/medir_fotos_fuentes.py`, repetible):
  - **Tanda A -- escaner.** El Worker de OpenCV.js era el cuello de botella
    de CARGA (3.4s de compilacion), no de deteccion/correccion (6.7ms/238ms,
    ya andaban bien): antes se creaba y terminaba en cada apertura de camara,
    pagando esa carga cada vez. Ahora `scannerWorkerSingleton.ts` lo hace un
    singleton de MODULO -- se crea una sola vez por pestana, nunca se
    termina al cerrar camara, se precalienta al montar `CapturaPanel`
    (entrar a un producto). El manejo de mensajes por apertura sigue
    aislado (`addEventListener`/`removeEventListener`, nunca `onmessage=`
    unico, que se pisaria entre aperturas). De paso: layout horizontal
    (celular apaisado o ventana poco alta, `useVentanaApaisadaBaja`), estado
    visible del escaner (cargando/buscando/detectado/error), toggle
    ON/OFF, y `escalarPuntosDeteccion` extraida como funcion pura con test
    (antes `CameraCapture.tsx` no tenia ningun test de geometria).
  - **Tanda B -- catalogo/subida/miniaturas.** Tres cuellos de botella
    reales, medidos:
    1. *Catalogo*: `resolver_modelos_packing` abria
       `DESCARGA CONTENEDORES.xlsx` con openpyxl en CADA llamada (98% del
       tiempo). Ahora `_leer_filas_packing_cacheado`
       (`functools.lru_cache(maxsize=1)`, clave ruta+`mtime_ns`+tamano)
       parsea la hoja UNA vez por version del archivo; el filtro por
       prefijo/numero/`solo_new` queda en memoria
       (`resolver_modelos_packing_con_new`). Beneficia tambien a TOGroup
       (mismo parseo) sin cambiarle el comportamiento.
    2. *Subida*: `agregar` rearmaba el PDF COMPLETO en cada foto, bajo el
       `_LOCK` GLOBAL (0.43s la foto 1, 1.64s la 40 -- un manual de 40
       bloqueaba a TODOS los dispositivos del packing por ~40s). Ahora el
       PDF se arma en DIFERIDO: cada mutacion solo "marca pendiente"
       (`_marcar_pdf_pendiente`, borra el PDF vigente -- sin marcador nuevo,
       sobrevive un reinicio del backend gratis) y `_asegurar_pdf` lo rearma
       recien cuando `resolver_fuentes_bigdata` lo necesita de verdad (unico
       lector real, confirmado por grep). `_asegurar_pdf` corre bajo el
       MISMO `_LOCK` que las mutaciones (si no, un `agregar` concurrente
       mientras se arma deja un PDF con una pagina de menos que nadie
       vuelve a marcar pendiente). Un PDF IMPORTADO (`.importado`) nunca se
       marca pendiente ni se rearma -- el guard vive en la funcion
       compartida, no en cada call-site.
    3. *Miniaturas*: generarlas en el servidor tarda 28ms -- la cache en
       DISCO del plan original se descarto (YAGNI). Lo que si importaba:
       `Cache-Control: no-store` hacia que el celular volviera a bajar todo
       por Funnel en cada render. Ahora la URL lleva `?v=<mtime_ns de la
       foto>` (el catalogo lo da, `referencia_v`/`llegada_v`) -- con `v`
       correcto, `private, max-age=31536000, immutable` (nunca `public`:
       son fotos detras de sesion); si `v` no coincide, 409
       (`FotoFuenteVersionDesactualizadaError`, nunca se sirve contenido
       nuevo bajo una URL vieja); sin foto, 404
       (`FotoFuenteNoEncontradaError`). Blob local instantaneo al capturar
       (ya existia via la cola de subida), `loading="lazy"`/
       `decoding="async"`, y `ImagePreview` con upgrade progresivo (muestra
       la miniatura chica YA cacheada mientras la grande carga atras).
  - **Tanda C -- filtro "Solo nuevos"/"Todos".** `catalogo_packing` acepta
    `solo_new` (`?todos=1` en la ruta); con `solo_new=False` la columna NEW
    se vuelve opcional y cada tarjeta lleva `es_new`. Selector segmentado
    persistido en la URL (mismo patron `useSearchParams` REPLACE de esta
    pantalla), badge NEW en modo "Todos", banner "Ver Todos" cuando "Solo
    nuevos" queda vacio (nunca empeora los otros errores del packing --
    numero inexistente/prefijo no coincide siguen fallando igual en
    "Todos", solo que ahi tambien se ve el mismo error).

- **Fase 7** (2026-09-23), primera prueba real en celular con capturas del
  packing 2026-80:
  1. *Bug: referencia con rayas de colores.* `TFBLI2123_A.png` (RGBA
     3000x2200) guardaba basura de color bajo los pixeles con alfa 0 --
     `_miniatura_desde` hacia `convert("RGB")` directo, que descarta el
     alfa sin mirarlo y deja esa basura a la vista. Arreglo en la raiz: un
     unico helper `_a_rgb()` compone sobre fondo BLANCO usando el canal
     alfa como mascara antes de aplanar -- usado en los 3 sitios que antes
     hacian `convert("RGB")` a secas (`_normalizar`, `_rearmar_pdf`,
     `_miniatura_desde`).
  2. *Fuente de "Referencia".* Deja de ser la imagen de portal
     (`BASURA_UI`) y pasa a ser la foto real del repositorio
     SAFARI/AUTOPARTES por SKU -- mismo resolver que ya usa la ficha
     tecnica (`image_service.resolve_image`, prioridad
     safari/autopartes segun linea de negocio). SKU y linea de negocio
     salen de la misma fila de ZK que ya usa `catalogo_packing` (columnas
     `SKU`/`MAQUINARIA` de TOTAL_ZK). Sin SKU o sin imagen en SAFARI:
     `tiene_referencia=False`, nunca vuelve a BASURA_UI.
     `construir_fuentes`/Copilot NO cambian, siguen con BASURA_UI. La
     version `?v=` sigue saliendo del `mtime_ns` del archivo resuelto, sin
     cambios en el mecanismo.
  3. *Borde mas visible.* La tarjeta de comparacion pasa de 1px a 4px de
     borde (clases aparte en `index.css`, `.tarjeta-fuente*` -- nunca se
     toco `.card-surface` compartido con el resto de la app) + una franja
     de texto arriba con el estado en palabras ("LISTO"/"PARCIAL"/"SIN
     FUENTES"), mismo par de tokens texto/fondo que ya usan los chips de
     observaciones (contraste ya resuelto en los dos temas).
  4. *Plantilla en ventana propia.* `CatalogoPackingGrid.tsx` extrae la
     grilla+consulta+resumen (sin el filtro, que queda aparte en
     `FiltroSoloNuevosTabs` para que la plantilla lo pueda poner en su
     barra pegajosa) de `FotosFuentesPage.tsx`, y `CapturaPanel` se
     exporta tal cual -- las dos vistas comparten exactamente el mismo
     codigo. Ruta nueva `/fotos-fuentes/plantilla` (con
     `ProtectedRouteSinShell`: misma barrera de sesion que el resto, pero
     sin `AppShell` -- ni menu, ni header, ni banners), abierta con
     `window.open` desde un boton nuevo en la pantalla normal. Barra
     compacta pegajosa (packing, filtro, resumen, "Cerrar" ->
     `window.close()`); la grilla usa mas columnas (`xl:grid-cols-4
     2xl:grid-cols-5`) al tener toda la ventana disponible. Tocar una
     tarjeta abre `CapturaPanel` DENTRO de la misma ventana (estado en su
     propia URL/`useSearchParams`, no la del resto de la app); "Volver"
     limpia el parametro `modelo` y regresa a la grilla.

### Fase QC (2026-09-25): control de calidad del contenedor sin WhatsApp/Word

Plan completo: `PLAN_CONTROL_CALIDAD_20260925.md` (raiz del repo). Reemplaza el
proceso de "vista rapida en PDF de Google -> fotos por WhatsApp con
'observacion si/no' + SKU -> informe a mano en Word" por el visor de packing
(ventana propia, estilo visor de PDF de Drive) con veredicto por hoja.

**Tanda QC-A -- veredicto de un toque en la hoja del visor**

- *Datos.* `observaciones.json` de la captura de ESE packing
  (`PACKING/<id>/<modelo>/`) gana tres campos, todos opcionales:
  `veredicto` (`CONFORME` | `OBSERVACION`; ausente = pendiente),
  `revisado_por` (usuario de la SESION, lo pone la ruta a partir de
  `require_calidad_o_admin`, nunca el cuerpo del pedido) y `revisado_at`
  (UTC, ISO 8601). Un archivo anterior (solo `chips` + `texto`) sigue siendo
  valido y cuenta como pendiente. `POST /api/fotos-fuentes/{modo}/{modelo}/veredicto`
  (`guardar_veredicto`): conjunto cerrado, `OBSERVACION` exige al menos un chip
  de `OBSERVACIONES_CHIPS` (nota de hasta 500 caracteres) y `CONFORME` guarda
  sin chips ni nota; se valida TODO antes de resolver la captura, asi un pedido
  invalido nunca crea la carpeta del modelo. El formulario viejo de
  `CapturaPanel` (`guardar_observaciones`) conserva el veredicto y quien/cuando
  lo dio, y no deja una `OBSERVACION` sin motivos.
- *Bug preexistente corregido.* `POST .../observaciones` respondia 400 "Tipo
  desconocido 'observaciones'" desde la Fase 5: la ruta generica
  `/{modo}/{modelo}/{tipo}` (`agregar`) estaba declarada ANTES y FastAPI toma
  la primera que calza. Las rutas de 3 segmentos con nombre propio
  (`observaciones`, `veredicto`) ahora van antes de `agregar` (comentario en
  `routes/fotos_fuentes.py` + prueba de regresion por API).
- *La hoja.* `HojaRevision.tsx` envuelve la misma `TarjetaComparacion`
  (Referencia vs Llego): sello del veredicto (CONFORME / OBSERVACION /
  PENDIENTE DE REVISION, con quien y cuando), "✓ Conforme", "⚠ Observacion" y
  "📷". El sello NO cambia el color rojo/ambar/verde de la tarjeta, que sigue
  saliendo solo de los conteos de fotos.
- *Conteo de toques.* Conforme = **1** (✓ Conforme; pasa solo a la siguiente
  hoja pendiente). Con observacion = **4** (⚠ Observacion, chip, 📷 foto de
  evidencia, Guardar observacion); la nota es un textarea normal, el microfono
  del teclado del celular ya dicta. De OBSERVACION a conforme pide confirmar
  (borra motivos y nota).
- *Foto directa.* "Llego" sale de la PRIMERA foto del grupo ALLI (Producto) de
  la captura de este packing (`foto_llegada`), asi que el 📷 de la hoja abre
  `CameraCapture` solo con el grupo Producto (sin escaner: son fotos del
  objeto) y sube a ALLI con la cola de `useSubidaEvidencia` (de a una, en
  orden, se pausa en el primer error con Reintentar/Descartar; al vaciarse se
  refrescan catalogo y estado UNA vez). Sin `getUserMedia`, cae al input de
  archivo con `capture="environment"`, igual que `CapturaPanel`. Las fotos
  posteriores a la primera del mismo modelo son la evidencia. La camara se
  monta en un portal fuera de la columna con `zoom` para que no salga
  escalada.
- *Barra y filtros.* "N de M revisados" junto al resumen de fotos, filtro
  "Solo pendientes" en el menu ⋮ (parametro `pendientes=1` de la URL; afecta
  hojas, miniaturas, pildora y busqueda, no la navegacion de un modelo
  abierto ni el conteo), miniaturas marcadas ✓ / ⚠. Un veredicto se pinta al
  instante en el catalogo en cache; si el servidor lo rechaza se restaura y se
  avisa arriba con el nombre del modelo.
- *Verificacion.* pytest fotos_fuentes/authorization/control_calidad/api,
  vitest del feature y Playwright real (Vite dev + API simulada, sin tocar el
  backend productivo) a 1280x800, 390x844 y 844x390.
- *Pendiente de prueba real:* celular real con el equipo de calidad
  (MLUIS/QJOSEPH) en un contenedor.

**Tanda QC-B -- informe del contenedor automatico (reemplaza el Word)**

- *Servicio.* `informe_calidad_service.py` (solo lectura). `GET
  /api/fotos-fuentes/packing/{prefijo}/{numero}/informe[?todos=true]`
  (`require_calidad_o_admin`, cupo propio de 10/min: dibuja decenas de fotos)
  devuelve un PDF armado con Pillow y guardado con la misma llamada que
  `_rearmar_pdf` (A4 a 150 dpi, sin dependencias nuevas): **portada** (packing,
  fecha, alcance NEW/todos, revisores, totales conformes / con observacion /
  pendientes), **una pagina por modelo con observacion** (SKU, modelo,
  descripcion, foto de referencia vs llego, motivos + nota, quien y cuando,
  hasta 6 fotos de evidencia = las de ALLI posteriores a la primera; lo que no
  entra se cuenta en "y N foto(s) mas"), **tabla de conformes** y **lista de
  pendientes** (paginadas). Con pendientes sale **PARCIAL** en la portada, en el
  pie de TODAS las paginas y en el nombre (`Informe_calidad_P2026-7_PARCIAL.pdf`).
- *Reglas heredadas del GET de descarga.* Nunca escribe nada (ni arma los PDF
  de fuentes pendientes: prueba que compara el arbol de BIGDATA antes/despues);
  las fotos de evidencia se leen solo si quedan dentro de BIGDATA_DIR; las rutas
  del servidor nunca salen ni en el PDF ni en los errores (`_sin_rutas` limpia
  el mensaje del pipeline, que a veces nombra el Excel de packings); nombre de
  descarga saneado; 401 sin sesion; sin 403 para CONTROL_CALIDAD; una foto
  ilegible sale como "sin foto" en vez de romper el informe.
- *Aviso.* Al guardar el ultimo veredicto pendiente de los modelos NEW del
  packing, `POST .../veredicto` llama a `avisar_si_revision_completa`, ya fuera
  del candado del guardado y a mejor esfuerzo (un fallo se loguea, nunca rompe
  el guardado): `notification_service.enviar` con "Packing P2026-7 revisado: n
  observaciones" (in-app siempre + push a las suscripciones; sin cola de
  reintentos), una sola vez por packing (`referencia`
  `REVISION_CALIDAD:<id>`). El enlace abre el visor del packing.
- *Visor.* Boton "Informe del contenedor" en la barra (en celular va dentro del
  menu ⋮), con aviso "Armando el informe..." y sin doble clic mientras tarda;
  al terminar la ultima hoja, el aviso verde ofrece "Sacar informe". Un error
  del servidor sale en la misma alerta cerrable de la descarga de fuentes.
- *Medicion.* 24 hojas revisadas = 24 toques (Playwright); informe parcial y
  completo descargados desde el visor; ver `tests/test_informe_calidad.py`.
- *QC-C (no entra en esta ronda).* CLAUDE.md seccion 4: el bridge de Copilot no
  esta validado de punta a punta. Queda anotado para despues -- siempre como
  sugerencia que un humano confirma, nunca un veredicto automatico: (a) resumen
  ejecutivo del informe redactado por Copilot a partir de las observaciones;
  (b) sugerencias de observacion comparando la foto de referencia con la de
  llegada.

### Fase 8 (2026-10-05): reglas por tipo de foto, camara propia, original en la web e informes completos

Pedido del usuario (Jhordy), cuatro frentes + interfaz mas compacta:

- **Reglas de cada tipo** (`features/fotos-fuentes/reglasFotos.ts`, una sola fuente para la camara de la hoja
  y la de la captura): *Producto* = buen estado, sin observaciones, **foto o video** (lo que muestra un defecto
  va en Evidencia); *Manual* = **solo hojas legibles**; *Especificaciones* = opcional, **se recomienda la
  etiqueta del producto** (la hoja del visor lo decia con un boton; Jhordy lo quito el 2026-12-12). La regla se ve sobre la imagen en vivo (con ⓘ para el detalle) y bajo cada opcion del
  desplegable de tipos.
- **Manual con escaner guiado** (`evaluarHoja.ts` + `deteccionHoja.ts`): el disparador **espera** a que el
  escaner vea la hoja entera (4 esquinas a 1,5 % del borde o mas), llenando >= 80 % de lo que cabe, de frente
  (lados opuestos dentro de 1,3x), quieta y enfocada (varianza del laplaciano >= 120 y >= 45 % del mejor valor
  reciente). La guia dice que corregir ("Se corta la hoja", "Acerca el celular", "Gira el celular a vertical",
  "Ponte de frente", "Mantén firme", "Enfoca"). **Auto** (por defecto) dispara solo tras ~0,6 s de hoja lista y
  una sola vez por hoja (hay que dejar de verla lista para que dispare otra). Si en 8 s no logra una hoja lista
  ofrece "No detecta mi hoja: fotografiar sin guia" (portada oscura, papel casi sin texto: nunca deja sin
  salida); si OpenCV no carga, tampoco bloquea. Todos los umbrales estan juntos en `UMBRALES_HOJA`.
  El escaner es "mas potente": ademas de bordes (Canny) busca la hoja como mayor mancha clara u oscura (Otsu) y
  acepta contornos de 5-6 vertices por su rectangulo minimo; la hoja enderezada ademas queda con el papel parejo
  (se divide por el fondo cerrado/suavizado, solo si la imagen es mayormente clara) y sin borde de mesa.
  Probado con **OpenCV real** (`deteccionHoja.test.ts`, escenas sinteticas) y en **Chromium con camara
  simulada** (video MJPEG de una hoja): las 6 situaciones (buena / cortada / chica / borrosa / inclinada /
  vacia) dan el aviso correcto, y la buena dispara una vez y sube original + corregida. Umbrales de nitidez
  calibrados con texto sintetico: **falta afinarlos con un celular real**.
- **Video dentro del sistema** (`useGrabadorVideo.ts`): MediaRecorder sobre el flujo de la camara de la app (MP4
  donde el navegador pueda, si no WebM; con sonido si hay microfono; tope 2 min ~ 37 MB). Ya no se usa
  `<input capture>` (camara nativa). "Elegir video" (galeria, sin `capture`) esta siempre junto a "Grabar video"
  para adjuntar uno ya hecho (2026-12-01; antes solo aparecia si el navegador no podia grabar). La hoja del visor y la captura del modelo suben el video por su cola (mismo orden y mismo
  Reintentar/Descartar que las fotos).
  **Calidad medida (2026-12-04):** 8 videos reales salian H.264 1080x1920 a **6-8 fps** (545-1194 kbps aunque se
  piden 1,5 Mbps) y con audio AAC 48 kHz sin huecos, pero con el fondo apagado entre palabras (supresion de ruido).
  Desde entonces el microfono del video va sin filtros de voz (`noiseSuppression`/`echoCancellation`/
  `autoGainControl` en false: tambien borraban el ruido del producto) y la camara pide `frameRate: { ideal: 30 }`.
  La causa de los 7 fps no esta probada (codificador del navegador o camara con poca luz); si un video de prueba
  sigue en ~7 fps, el paso siguiente es grabar en 720p.
- **Camara del celular sin salir de la app** (`useCamara.ts`): zoom (pasos y pellizco), linterna y cambio de
  lente, **solo donde el celular los ofrezca** (`getCapabilities`; en iPhone casi nunca hay zoom ni linterna).
  Enfoque continuo si el celular lo permite.
- **Cola sin trabarse (2026-12-18, pedido de Jhordy):** con un corte breve de senal, un `fetch` de subida podia
  quedar colgado hasta su tope (4 min foto, 15 min video) y la cola parecia trabada hasta recargar. Ahora fotos,
  corregidas y videos suben por `subirVigilando` (`api/client.ts`, XHR con avance): 30 s sin avanzar (o 2 min
  esperando la respuesta) corta con `SUBIDA_SIN_AVANCE` (status 0, reintentable). En la hoja y la ventana propia
  (`useSubidaEvidencia`) se ve el motivo mientras reintenta, «Reintentar ahora» no espera el turno y el evento
  `online` reintenta al instante; en la camara esa toma se marca con «!». La captura del modelo (`CapturaPanel`)
  manda ahora el id de la foto (`foto_id`, sin duplicar al reintentar) y al volver la senal reintenta lo detenido.
- **Control Packing UL como la ventana propia (2026-12-18):** en la vista del sistema la franja de cada tarjeta dice
  si ya se reviso (`FRANJA_POR_REVISION`: PENDIENTE DE REVISION hasta guardar, SIN OBSERVACIONES / CON OBSERVACION),
  ya no «LISTO» por tener 3 fotos; el resumen dice «X de N revisados» (el desglose de fotos, en pantallas anchas) y
  el boton ⬇ (`MenuDescargar`) saca los tres informes con su vista previa. La hoja de la ventana propia conserva la
  franja de fotos bajo su propio sello.
- **Estilo C, "todo a una mano" (2026-12-18, elegido por Jhordy entre 3 maquetas):** arriba solo el modelo y «Listo»;
  la imagen usa todo el ancho (en 360x740 pasa de 324x432 a 360x480). Sobre la imagen: la regla en una linea (ⓘ la
  abre) y la foto de referencia. Abajo, de arriba a abajo: barra con linterna, zoom en pasos (.6/1/2/5/10, solo los
  que el celular ofrece) y cambio de camara; fila deslizable con Ficha y los tipos (Producto, Evidencia, Manual,
  Especificaciones; adios al desplegable) mas Escaner/Auto cuando corresponden; y la fila del disparador: la ultima
  toma con el total (al tocarla se abre la tira: ver, reordenar y borrar como antes), el disparador y Video.
- **Foto a tamano original desde la web**: `GET /api/fotos-fuentes/{modo}/{modelo}/{tipo}/{indice}/original`
  (y `?original=true` en Llego / Referencia) sirven el archivo guardado (hasta 2000 px por lado) con el mismo
  contrato `?v=` que las miniaturas. `VisorImagen` (zoom con pellizco/rueda, arrastre, doble toque = 1:1,
  medidas en px, descargar, flechas entre las fotos del tipo). Antes la vista "grande" de las fotos tomadas era
  la miniatura de 240 px.
- **Informes con TODAS las fotos**: el de calidad ya no corta la evidencia en 6 (hojas de continuacion), incluye
  las fotos pasadas a Producto cuando ya habia evidencia en OBS (el caso real que se perdia) y agrega un
  **anexo fotografico** con Producto y Especificaciones de los modelos conformes y pendientes (del Manual solo se
  cuentan las paginas: su PDF es aparte). El de marketing ya no tiene tope de 9 fotos por modelo (hojas "hoja 2
  de 3"); el Manual solo rellena huecos de la primera hoja.
- **Interfaz compacta**: la captura del modelo pasa de ~3000 px a ~1200 px en el celular (una tarjeta con
  pestanas por tipo, fotos como miniaturas, acciones en una fila, menu ⋯ por foto, observaciones y "sin placa"
  plegados); grilla del packing y hoja del visor mas compactas. Pendiente: el resto de pantallas del sistema.
- Se quito la seccion "Imagen del producto" (fondo de la imagen) de la pantalla de edicion de producto.

Pendiente de prueba real: camara de un celular real (nitidez, zoom, linterna, lente, grabacion con sonido) y un
packing real con el informe completo (el PDF crece: una hoja de anexo por modelo con fotos).

### Fase 9 (2026-10-07): vista previa editable de los informes

Pedido: "antes de descargar cualquier informe tiene que haber una vista previa y
poder editar los títulos o textos si se desea y luego si el usuario gusta se
descarga con los cambios aplicados en la vista previa, sea para marketing,
completo y CCA".

- Los tres informes del botón de descarga (completo, ID/marketing, CCA y BIDATA)
  ya no se bajan directo: abren `VistaPreviaInforme` (ventana a pantalla completa).
- **Misma maqueta que el PDF**: `informe_marketing_service._maquetar` calcula dónde
  va cada texto y cada foto; el PDF lo dibuja (`_dibujar`) y la vista previa lo
  recibe por `POST /api/fotos-fuentes/packing/{prefijo}/{numero}/informe-marketing/vista-previa`
  y lo pinta en SVG (fotos con la miniatura de siempre, `?grande=true` = 400 px).
  Sin edición, el PDF sale **idéntico byte a byte** al de antes (verificado con los
  tres informes y hojas de continuación).
- **Editable**: título y subtítulo de la portada; por modelo, encabezado
  ("Modelo: X - SKU: N"), etiqueta ("PRODUCTO NUEVO"; vacía = sin etiqueta) y notas
  (una por línea). Aplica a todas las hojas del modelo. **No editable**: el pie
  (packing y número de hoja) y la marca INFORME PARCIAL.
- La descarga con cambios es `POST .../informe-marketing` con `{"textos": {...}}`;
  sin cambios se usa el GET de siempre. `leer_textos` valida tipo y largo (título
  150, etiqueta 60, nota 600, hasta 10 notas) y quita saltos/caracteres de control.
- Lo editado **nunca se guarda en el servidor** ni cambia `observaciones.json`: solo
  viaja en el PDF. En el equipo se recuerda en `localStorage` por packing y tipo de
  informe hasta "Restaurar textos originales".
- Si las notas no entran en la hoja (más de 5 líneas) la vista previa lo avisa.
- La fuente de la vista previa es Calibri si el equipo la tiene (Windows); en un
  celular sin Calibri el ancho de las letras puede variar un poco respecto del PDF.
- Pruebas: `tests/test_informe_marketing.py` (validación, misma maqueta que el PDF,
  lo editado no toca lo guardado, API), `VistaPreviaInforme.test.tsx` y el flujo en
  navegador real (escritorio y celular, 22/22).

## Pendiente de verificar

Nada de esto se probo todavia contra Copilot real con 3 PDF adjuntos.

## Fase 10 -- Peso del informe: original / medio / bajo (2026-10-09)

Thunderbird no deja adjuntar archivos de mas de ~121 MB y un informe con muchas fotos
puede pasarse. Antes de descargar, la interfaz ofrece hasta tres versiones con su peso:
`original` (el PDF de siempre, byte a byte), `medio` y `bajo`. Nunca es un ZIP: se
achican las fotos en si (lado mayor 1600 / 1000 px y JPEG 72 / 55) y las paginas
dibujadas. Medio y bajo solo se listan si pesan menos que la original (y bajo menos que medio).

- Fuente unica: `informe_peso.py` (perfiles + `recomprimir`, que nunca devuelve algo mas pesado que la entrada).
- `GET .../informe-opciones?informe=marketing|calidad[&area=..][&todos=true]` devuelve los pesos.
  Marketing los estima (suma los bytes reales de las fotos y recomprime una muestra de 8);
  calidad los mide codificando las paginas ya dibujadas. `exacto` dice cual es cual.
- `?calidad=original|medio|bajo` en los tres PDF (`informe`, `informe-marketing` GET y POST).
  Sin el parametro sale la original, identica a antes.
- Interfaz: selector de peso en la vista previa de los informes de marketing y una ventana
  corta antes de bajar el resumen de calidad. Solo lectura: no toca fotos ni observaciones guardadas.

## Fase 10 (2026-10-12): pasarela de fotos y tiempo real entre revisores

- **Pasarela**: cada tarjeta (grilla, visor en ventana propia) muestra TODAS las fotos de
  Referencia (`BASURA_UI/<MODELO>_ALLI/`, la `MODELO_A` de siempre primero, o SAFARI si no hay
  scrapeo) y de Llegó (todas las ALLI de la captura de ESTE packing), con flechas y deslizar, sin
  abrir la vista detallada. `referencia_vs`/`llegada_vs` en el catalogo; `?i=N` en las rutas de
  foto (la 0 es la de antes, las URLs viejas siguen sirviendo lo mismo).
- **Tiempo real, sin SSE**: `GET /packing/{p}/{n}/vivo` (solo carpetas locales del packing,
  barato) cada 4 s por pantalla; si su `firma` cambia (foto nueva, veredicto) el cliente vuelve a
  pedir el catalogo. Pestaña oculta = pausado.
- **Quien revisa que**: `POST /packing/{p}/{n}/revisando/{modelo}` cada 20 s mientras el modelo
  esta abierto (CapturaPanel o panel de observacion de la hoja); caduca solo a los 45 s
  (`fotos_fuentes_presencia.py`, en memoria del proceso). La tarjeta muestra "Revisando ahora:
  NOMBRE" y el veredicto con quien lo dio. Es un aviso, no un candado: no bloquea a nadie.
- Requiere reconstruir el frontend y REINICIAR el backend (rutas nuevas).

## Fase 11 (2026-11-28): observaciones a la vista y zonas de paso

- **Evidencia en la tarjeta**: el catalogo trae `evidencia` (`versiones` de las fotos OBS de ESTE
  packing + cantidad de videos OBS, ya leidas en `_estado_capturas`, sin ir de nuevo a la red). Una
  tarjeta con observacion muestra «⚠ EVIDENCIA N 📷 · M 🎥 · AREA» (area = lo que va entre parentesis
  en cada motivo: ID, CCA, BIDATA) y hasta 4 miniaturas; tocar una abre el visor con todas. Sin
  fotos sale en rojo («Sin fotos de evidencia»). Los videos solo se cuentan.
- **Solo observaciones** (`tieneObservacion`, `busquedaCatalogo.ts`): boton en la grilla normal y
  tercera opcion del menu ⋮ del visor (`?observaciones=1`, excluyente con `pendientes=1`).
- **Mismos filtros en las dos vistas (2026-12-18, pedido de Jhordy):** la grilla del sistema tiene los del menu ⋮ de la
  ventana propia: Todas las hojas / Solo pendientes / Solo observaciones (`TEXTO_HOJAS`, `pasaHojas`, `hojasDeUrl` en
  `busquedaCatalogo.ts`) e Incluir / Solo repuestos. Van en la URL con los mismos parametros y «Abrir en ventana
  propia» los lleva.
- **Zonas de paso** (`components/images/ZonasPaso.tsx`): las flechitas de la pasarela y del visor a
  pantalla completa pasan a rectangulos altos a cada lado. La zona corta el `pointerdown`: el area
  del visor captura el puntero para arrastrar y, si lo recibia, el clic nunca llegaba a la flecha
  (por eso las flechas del visor no respondian; reproducido en el navegador). Con la foto ampliada
  las zonas se esconden para poder arrastrar.
- Requiere reconstruir el frontend y REINICIAR el backend (`evidencia` en el catalogo).

## 2026-12-04: motivo «Calidad Producto» y el texto de la hoja al abrir el producto

- **«Calidad Producto (CCA)»** en `OBSERVACIONES_CHIPS` (backend y `fotosFuentes.ts`): va en CCA porque
  es calidad, no descripcion (BIDATA) ni diseno/web (ID). Como todo CCA, no llega a la ficha TOGroup
  (`_texto_observaciones_calidad` descarta los `(CCA)`); si a los informes y a la OT.
- **El panel del producto muestra lo escrito en la hoja**: `ObservacionesForm` (CapturaPanel) solo
  mostraba `texto`, pero desde 2026-10-02 la hoja escribe en `detalles` (181 de 211 observaciones
  reales tenian `texto` vacio). Ahora muestra el detalle de cada motivo marcado y las cajas (solo
  lectura; se edita en la hoja).
- **Bug corregido**: `guardar_observaciones` reescribia el archivo sin `detalles` ni
  `cajas_revisadas`/`cajas_con_observacion`. Ahora los conserva (el detalle, solo de los motivos que
  siguen marcados).
- Requiere REINICIAR el backend: sin reinicio, guardar con «Calidad Producto» da error.

## Fase 12 (2026-12-04): ficha técnica en la revisión y papelera en la cámara

Pedido de Jhordy, con vista previa aprobada.

- **Ficha en la tarjeta**: `TarjetaComparacion` muestra Referencia | Llegó | Ficha (`MiniaturaFicha`,
  `FichaPacking.tsx`). Tocarla abre la MISMA ficha de `/ficha` (`TechnicalSheetPreview` sin `edicion`,
  solo lectura). Para todos los productos y todos los que revisan packings (también MARKETING y
  GARANTIAS, que no entran a productos): `GET /api/fotos-fuentes/ficha` (`ficha_packing`, solo GET,
  misma búsqueda que `/api/products/by-model`). Sin lista de categorías: Jhordy la descartó.
- **Ficha en la cámara**: `CameraCapture` recibe `ficha`; botón «Ficha» arriba y pestañas Foto | Ficha
  técnica en el mismo panel dorado de la referencia (`FichaCamara`: especificaciones y características
  con valor). La usan `HojaRevision` y `FotosFuentesPage`.
- **Modelo NEW (sin ficha)**: en vez de un hueco, la rueda de Mahoraga (`RuedaMahoraga`, el dibujo de
  `MahoragaWheel`) gira con cada toque y cambia de frase (`SinFicha`). Easter egg pedido por Jhordy.
- **Arrastrar y borrar en la cámara, sin botones nuevos**: mantener presionada una miniatura ya subida
  la levanta; al moverla las demás se deslizan a su lugar (FLIP con `animar`, respeta el ajuste
  «Animaciones»). Mientras se arrastra aparece una papelera encima de la tira; soltar ahí la borra:
  la miniatura sube girando y desaparece, y `useSubidaEvidencia.borrar` la quita del servidor
  (`eliminarFoto`) en la misma fila que `reordenar`, bajando un lugar las de después. Solo fotos ya
  subidas (las que están subiendo y los videos no se arrastran), igual que el reordenar de antes.
- Con el backend viejo (antes de reiniciar) la ficha no carga y la cámara dice «No se pudo cargar la
  ficha»; el resto funciona.
- Requiere reiniciar el backend (ruta nueva). Sin cambios en la base.

## Fase 13 (2026-12-12): medidas solas, varias fotos y la hoja en el celular

Pedido de Jhordy. Solo pantalla, sin reiniciar el backend.

- **Medidas y peso** (`MedidasProducto.tsx`): primero las medidas, después el peso, sin botón. Se guarda
  solo 0,8 s después de dejar de escribir o al salir del campo, y nunca a medio escribir. Si falla, lo escrito se queda
  con «Reintentar»; no reintenta solo. Lo medido en otro packing se propone y hay que confirmarlo.
- **Barra de página y zoom** (`PildoraVisor`): fija al pie, ya no flota encima de los campos.
- **Elegir varias** fotos y quitarlas juntas (`FotosDelGrupo`): se borran por **versión**, no por número, porque otro
  celular puede estar moviéndolas a la vez.
- **Etiquetas**: se quitó la recomendación de la hoja. El tipo Especificaciones sigue igual.
- **Celular**: la hoja mide lo que su contenido, barra con botones de 38 px y sin desborde a 360 px. Con un modelo
  abierto, «Descargar» queda solo en la vista de páginas.
- **Historial**: busca al escribir.

## Fase 14 (2026-12-12): varias cajas, historial y NEW de verdad

Pedido de Jhordy. Pantalla y servidor: exige reiniciar (tabla nueva, se crea sola).

- **Varias cajas** («📦 Viene en varias cajas», `MedidasProducto`): cada caja con nombre, fotos, medidas y peso
  (`medidas.json` → `cajas`, hasta 30). El peso del modelo es la suma, y queda vacío mientras falte pesar una
  (`_peso_total`): una suma a medias engaña. Las fotos van a Producto como siempre; la caja solo recuerda su versión
  (`_vincular_foto_a_caja`), así que reordenar o borrar no la confunde. El Excel de pesos lleva una fila por caja y la
  columna final `CAJA`. Una pantalla vieja no puede pisar las cajas: el servidor le pide actualizar la página.
- **Historial de observaciones** (`historial_observaciones`, tabla `observaciones_historial`): quién puso, cambió,
  confirmó (otra persona, lo mismo) o quitó, con fecha. No se edita ni se borra (triggers). Lo anterior al historial se
  anota la primera vez que alguien cambia esa observación. `observaciones.json` sigue siendo el estado actual.
- **«Data nueva (BIDATA)»**: motivo nuevo en `OBSERVACIONES_CHIPS`.
- **NEW** (`listar_modelos_packing_con_new`): lo marca el Excel de contenedores **o** el modelo no existe en
  BD_PRODUCTOS. Los repuestos no cuentan. Si la base no se puede leer, vale solo el Excel. Medido ese día: P2026-127
  pasa de 0 a 5 y P2026-112 de 0 a 1; los demás no cambian.
- **Control de packings y «Otras marcas»**: la lista tardaba 15-20 s porque leía de la red el `observaciones.json` de
  cada modelo, uno tras otro. `_leer_revision` lo lee en paralelo y queda en memoria (`_red`): 13 s la primera vez tras
  encender el servidor y 0,2 s después. Cada revisión guardada en la app la refresca al instante.

## Fase 15 (2026-12-19): qué se descargó, cuándo se terminó y qué fichas faltan

Pedido de Jhordy. Tablero de Control Packing UL (`control_packing_service.tablero`, `ControlPackingTablero`).

- **Descargados por hoy, semana, mes o año**, con flechas para ir hacia atrás (`rango`, la semana empieza el lunes). La
  fecha es la de [[OPERACIONES]] (`fechas_descarga`: lo que registró operaciones, si no Calidad, si no importaciones), no
  la de la carpeta, que se crea con solo abrir el packing. «Sin confirmar»: ya pasó la fecha prevista, pero nadie lo
  registró ni lo revisó; se ve en la lista y no se cuenta como descargado.
- **Revisión:** cuándo empezó y, cuando ya no falta ningún modelo, cuándo terminó: el día del último veredicto.
  Corregir un veredicto después mueve esa fecha.
- **Fichas que faltan** (solo administrador, `_fichas_faltantes`): los modelos del packing, sin repuestos, que no están en
  BD_PRODUCTOS o no tienen especificaciones (misma regla que «Otras marcas», `_motivo_sin_ficha`) y en qué quedó cada uno
  en Fichas TOGroup. «Generada, falta guardarla» sigue contando como faltante. «Generar» abre Fichas TOGroup con el
  packing escrito (`?packing=`) o «Otras marcas» (`?otras=`, solo si Calidad ya lo terminó). Si la base no se puede leer
  muestra «—», nunca «Completas».
- En el celular cada packing es una tarjeta; ya no hay que deslizar la tabla de costado.
