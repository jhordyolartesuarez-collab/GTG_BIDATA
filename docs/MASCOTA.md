# Mascota de la interfaz (2026-10-23)

Pedido de Jhordy: una mascota curiosa que recorre GTG.BIDATA sin estorbar y ayuda a cada usuario a detectar
errores de su rol. Maqueta aprobada: https://claude.ai/artifact/Q59dNznqtXoYy3bBZiKeYQ (solo para verla, no es
código del repo).

## Decisiones

- Permiso funcional `MASCOTA` (`permisos_service.PERMISOS`). Desde el 2026-11-27 (pedido de Jhordy) es **para
  todos los usuarios activos**: `OTORGAR_PERMISO_MASCOTA.cmd` (`permisos_usuario.py --todos --otorgar MASCOTA`); un
  usuario nuevo no la recibe solo, se vuelve a correr. Quitársela a uno = `permisos_usuario.py USUARIO --revocar
  MASCOTA`. `MASCOTA_ARCHIVOS` (leer el código) sigue solo para JOLARTE. Antes fue piloto solo de JOLARTE.
- Desde el 2026-12-03 (pedido de Jhordy) **la mascota es solo Bit**: se quitaron los otros personajes, «Cambiar de
  personaje» y «Dormir». La elección vieja guardada en un navegador (`gtg_mascota_personaje_<usuario>`) se ignora.
- La revisión arranca sola en cada pantalla que se abre.

## Fase 1 (esta rama): ver, señalar, explicar

`frontend/src/components/mascota/`: `Mascota.tsx` (montaje, permiso, rutas, errores de API), `motor.ts` (física
y comportamiento), `bit.ts` (SVG), `emotes.ts` (números cómicos), `hallazgos.ts` (qué señala), `Mascota.css`.

**Qué señala.** Nunca decide por su cuenta qué es un error: junta lo que la interfaz ya marca, así cada rol ve
lo suyo y ninguna regla de negocio (AVANCE, VIGENTE, FT.WEB, pendientes) se repite en otro lugar.
1. `data-mascota-aviso` (+ `data-mascota-gravedad` alta/media/baja, `data-mascota-detalle`): aviso declarado a
   propósito por una pantalla, con cifras del backend. Hoy: banner de conciliación (alta) y de mantenimiento,
   campana con avisos sin leer (baja), tarjeta "Errores Campo/Valor" del dashboard (media).
2. `#contenido [role="alert"]`: un error que la pantalla ya muestra (alta).
3. `#contenido [aria-invalid="true"]`: un campo ya marcado como inválido (media).
4. Errores de la API (`api/apiErrorEvents.ts`, emitido por `client.ts`): todo lo que no es GET, más sin conexión
   y 5xx. El texto sale de `describeApiError`, el traductor que ya existía: no hay traducción nueva. El mismo
   error se explica una vez por minuto.

Para que una pantalla nueva aparezca en la revisión basta con un `role="alert"` o un `data-mascota-aviso`.

**Garantías.**
- Solo lee la página: no hace clic, no escribe en campos, no llama a la API, no guarda nada en el servidor.
- Capa fija `z-index: 15` con `pointer-events: none`: por debajo de la cabecera, el menú móvil y todo modal.
  Solo el cuerpo y el globo reciben toques. Camina solo sobre el contenido, nunca sobre el menú lateral.
- Se esconde ante `dialog[open]`, `[aria-modal="true"]`, `.visor-marco`, `.visor-oscuro` (diálogos, cámara,
  visores, menú móvil). Si pasas el mouse apurado junto a ella, se aparta de un salto.
- No desplaza la página por su cuenta: si un error está fuera de la vista, pregunta "Mostrármelo".
- Se pausa con la pestaña oculta; a los 2 minutos sin actividad deja de pasear (los números cómicos siguen).
- Quieta mientras alguien escribe en un campo o se guarda algo.
- Con "Animaciones: Apagadas" (o reducidas) no camina, no salta ni actúa: aparece directo donde señala.
- Cualquier excepción del motor la apaga en silencio (`console.warn`), nunca rompe la app.

**Interacción.** Tocarla: corazones y un menú chico en fila: Revisar (esta pantalla), Escríbeme y Ocultar (hasta
recargar). Arrastrarla: se balancea; soltarla con impulso: rebota y puede quedar sobre una tarjeta.

**Números cómicos (2026-12-03).** Bit hace solo 45 números: 12 bailes, 16 gestos y 17 en los que se le separan las
piezas. Jhordy los aprobó en una vista previa: https://claude.ai/artifact/YVe3Kj8vVnF3Ea8HB7QrAH. Para no interrumpir:
- Empieza tras 20 s sin que nadie toque nada (`puedeShow`); después descansa de 1 a 2 minutos, el doble en celular. Pasa
  los 45 antes de repetir.
- Actúa solo con espacio vacío: `zonaLibre(x, pies, true)` revisa `ZONA_SHOW` (todo lo que ocupa un número) y no
  acepta texto, campos ni botones. Sin sitio, no actúa; si la página cambia debajo de él, se corta.
- Una tecla, un toque, el desplazamiento, un guardado o el mouse encima lo cortan en un cuarto de segundo
  (`cortarShow`). El mouse que pasa lejos no. Un diálogo lo esconde al instante.
- Las piezas sueltas no reciben toques (`.mascota svg { pointer-events: none }`), no suena nada y nunca pide el foco.
- «Guardando» = `queryClient.isMutating()` o un `aria-busy="true"` dentro de `#contenido`.

Un número nuevo: un elemento más en `EMOTES` (`emotes.ts`), una función de segundos a pose, sin DOM ni reloj. Debe
caber en `ZONA_SHOW`; si lleva `ya`, tiene que empezar y terminar armado. Lo revisa `emotes.test.ts` (subir el 45).

Despliegue: reconstruir el frontend (por `ACTUALIZAR_DESDE_GITHUB.cmd`), reiniciar el backend (el permiso nuevo
vive en el catálogo del backend) y correr `OTORGAR_PERMISO_MASCOTA.cmd`.

## Fase 2 (rama `claude/mascota-fase2`): "Llévame a corregirlo"

Para errores de DATOS. El globo ofrece un botón más; los dos nacen de un toque del usuario, la mascota sola nunca
navega ni enfoca:
- **"Llévame a corregirlo"** cuando el aviso trae `data-mascota-ir` (solo rutas internas que empiezan con `/`):
  navega ahí. Hoy: cada fila del Listado de productos con algo que se corrige a mano (lo que el usuario filtró o,
  sin filtro, su primer error), la tarjeta "Errores Campo/Valor" y el banner de conciliación.
- **"Llévame al campo"** cuando lo señalado es un campo de la misma pantalla (`aria-invalid`): lo enfoca.

**Qué campo.** El catálogo de pendientes del backend (`pending_flags.CATALOGO`) trae `campo_editor`: el `id` del
input del editor donde se corrige cada pendiente (Aplicación, Recomendaciones, Observaciones, Valor.1-4, primera
pareja Campo/Valor, primer Carac). Lo calculado (AVANCE) y los estados no tienen. La interfaz no decide esa
relación: la lee de `/api/dashboard/filtros`.

**Editor.** `buildProductEditUrl(modelo, pendiente)` agrega `?pendiente=<id>`. `ProductEditPage` abre la sección
del campo, lo enfoca y lo marca con `data-mascota-aviso` ("Aquí: …", con la definición del catálogo) para que la
mascota lo explique al llegar; en Campo/Valor salta a la pareja que el editor ya marca como inválida (ahora con
`aria-invalid`, antes solo en rojo). El guardado sigue por el pipeline de siempre con el clic del usuario.

**Rondas cortas.** Una pantalla con muchas filas con error muestra las 5 más importantes ("Encontré N: te
muestro las 5 más importantes"); la insignia cuenta todas. Cambiar de producto en el editor también dispara la
revisión (la ruta es la misma; cambia la consulta).

## Fase 4 (2026-11-27): bot de texto «Escríbeme», sin IA (reemplaza al modo Claude)

Plan completo: docs/PLAN_MASCOTA_SIN_CLAUDE.md. El menú de la mascota ofrece **«Escríbeme»** a todo el que tenga
`MASCOTA`. Abre un chat (`ChatMascota.tsx`) que entiende pedidos escritos con reglas, en el navegador, sin servidor
propio, sin clave de API y sin contraseña extra.

- **Cómo entiende** (`comandos.ts`): `entender(frase)` es pura. Normaliza (minúsculas, sin tildes), saca con patrones
  el caso («caso 45»), el packing («P2026-122», «packing 122», el año en curso si falta) y el modelo (un código con
  letras y números), y elige la intención por frases clave aceptando un error de tipeo en palabras de 5 letras o más.
  Si no reconoce nada, dice «No te entendí» con ejemplos de lo que sí sabe hacer: nunca inventa.
- **Qué hace**: lleva a cualquier pantalla del menú (etiqueta de `NAV_ITEMS` + `SINONIMOS`), abre la ficha, el editor
  o el historial de un modelo, un packing (con su modelo) o un caso, dice qué le falta a un producto con el catálogo de
  pendientes del servidor (botón «Llévame a corregirlo» al campo, como la fase 2), y señala un botón o campo de la
  pantalla («dónde está el botón Guardar»). Un número de 4 a 6 cifras es un SKU («ficha 23419»): primero busca su
  Modelo. Las acciones las ejecuta `motor.guiar`.
- **El chat es translúcido** y la mascota nunca se queda detrás de él: `zonaLibre` cuenta el panel como ocupado,
  así que se va a un hueco libre al lado (en un celular angosto, si no hay hueco, se ve a través del chat).
- **Poder = el del rol, nunca más.** Solo lleva a lo que `itemsVisibles(rol)` muestra en el menú (el mismo filtro del
  menú; ficha/editor/historial/packing/caso usan la pantalla del menú con el mismo `ProtectedRoute`), y consulta con la
  API de las pantallas y la sesión de quien escribe: el servidor revalida cada permiso.
- **Nunca guarda nada.** Lleva, consulta y señala; guardar, enviar o cerrar sigue siendo un clic del usuario en la
  pantalla de siempre (CLAUDE.md §1).
- **Agregarle vocabulario**: una frase más en `SINONIMOS` (pantallas) o en `VERBOS_*` (intenciones), con su caso en
  `comandos.test.ts`. Una pantalla nueva del menú ya queda disponible por su etiqueta.

### Fase 5 (2026-11-27): tecla «|», repuestos, fichas de un packing y cerebro Gemini

- **Tecla «|»**: llama a la mascota (si estaba escondida) y abre o cierra el chat. Mientras se escribe en un campo
  es solo un carácter. No se excluye Ctrl/Alt porque en teclados latinos «|» sale con AltGr.
- **Repuestos**: «repuestos de bomba», «stock del ZJ5132-S», «almacén filtro»: lo que sigue a la última de esas
  palabras es la búsqueda. Mismo filtro que la Consulta (`coincide`/`textoBuscable`, ahora en `features/almacen/comun.ts`).
  Responde con los primeros 5 (stock y ubicación) y lleva a `/almacen?q=…`, que muestra también los agotados.
- **Fichas de un packing**: «sube las fichas del packing 122» lleva a `/administracion/fichas-togroup?packing=P2026-122`
  con el packing ya escrito (después de cargar la vista compartida, para no pisarla). **«Iniciar lote» lo pulsa la
  persona**: la mascota nunca inicia lotes, ni scrapea, ni genera por su cuenta.
- **Cerebro Gemini** (`cerebro.ts`, `mascota_gemini_service.py`, `POST /api/mascota/pensar`): lo que las reglas no
  entienden (`entendido: false`) va a Gemini, si el servidor tiene `MASCOTA_GEMINI_API_KEY` (clave PROPIA, otro
  proyecto de Google, para no gastar la cuota de las fichas; vacía = apagado y queda el «No te entendí» de las reglas).
  El servidor solo **piensa**: arma la instrucción (pantallas del menú del rol, pantalla actual, la Ayuda que ve ese
  rol, reglas) y devuelve el `content` de Gemini tal cual (sus firmas de pensamiento vuelven intactas). Las
  herramientas que pide Gemini las corre el **navegador** con `ejecutar` de las reglas y la sesión de quien escribe:
  mismas intenciones, mismos permisos, el servidor revalida todo, nunca más que el rol y nunca guarda. Máximo 5 pasos
  por pregunta; la conversación se guarda en sessionStorage (últimos 24 mensajes).
- **Leer el código** (`leer_archivo`, `buscar_en_codigo`; `POST /api/mascota/archivos/*`): solo con el permiso
  `MASCOTA_ARCHIVOS` (JOLARTE). Solo `backend/app`, `frontend/src` y `docs` (.py .ts .tsx .css .md), nunca datos, `.env`
  ni logs; solo lectura. Ojo: con la clave gratuita Google puede usar lo que se le manda para mejorar sus productos.
- Agregar una herramienta: su declaración en `HERRAMIENTAS_APP` (servidor) y su intención en `INTENCIONES`
  (`cerebro.ts`), con el mismo nombre.

Despliegue de la fase 5: `ACTUALIZAR_DESDE_GITHUB.cmd` (frontend + reinicio del backend). Para encender el cerebro:
poner `MASCOTA_GEMINI_API_KEY=` (la clave nueva) en el `.env` del servidor y reiniciar el backend. Para que JOLARTE lea
el código: `OTORGAR_PERMISO_MASCOTA.cmd` (ahora también otorga `MASCOTA_ARCHIVOS`).

### Fase 6 (2026-11-27): libre para leer y operar la pantalla; guardar es siempre de la persona

Pedido de Jhordy: «todo lo que el usuario pueda hacer, la mascota también». Sin Claude in Chrome: la mascota usa la
sesión del navegador de quien escribe, así que nunca puede más que su rol (el servidor revalida cada permiso).

- **Lee todo lo que el rol ve** (`consultar_api`): cualquier `GET /api/...` del catálogo que arma el servidor desde
  `app.openapi()` (`catalogo_lecturas`: ruta, parámetros y la primera línea de su doc). Fuera del catálogo y bloqueado
  también en el navegador (`BLOQUEADAS` en `cerebro.ts` = `LECTURAS_EXCLUIDAS` del servidor): flujos en vivo, fotos,
  videos, PDF/Excel, la conciliación, los usuarios (tampoco lee las pantallas `/usuarios` y `/chats`) y la propia mascota. Respuesta recortada a 12.000 caracteres.
- **Opera la pantalla** (`pantalla.ts`): `leer_pantalla` (ruta, título, avisos, campos con su valor y opciones,
  botones, texto; nunca contraseñas), `escribir_en_campo` (input, lista, casilla; con el setter nativo + `input`/
  `change` para que React lo vea, probado en `manos.test.tsx`) y `pulsar` (botones, pestañas y enlaces internos).
  Navegar se hace en el momento y espera a que la pantalla cargue; señalar queda para el final.
- **Nunca guarda, en dos capas.** (1) `FINALES` (`pantalla.ts`): `pulsar` se niega a Guardar, Enviar, Aprobar,
  Eliminar, Iniciar, Confirmar, Subir, Importar, Generar, «Sin observaciones»… y a descargas; Gemini tiene la orden
  de señalar ese botón y dejarlo a la persona. (2) **Candado** (`api/client.ts`, la defensa real): durante 1,5 s tras
  un gesto de la mascota toda escritura (no GET) que salga por `fetchConEspera` se corta con 423
  `MASCOTA_NO_GUARDA`, así un botón que guarda de un toque o una lista que guarda al cambiar no envían nada. Un toque
  o tecla real de la persona (`isTrusted`; los clics de la mascota no lo son) lo abre al instante. Libres del
  candado: la propia mascota, los borradores (`/api/drafts`) y la vista compartida de Fichas TOGroup, que se guardan
  solos y no tocan producción. Techo conocido: exports.ts, las subidas por XHR y Supabase no pasan por
  `fetchConEspera`, pero piden un archivo o la cámara, que la mascota no puede elegir.
- Hasta 10 pasos por pregunta. Lo que leen las herramientas (pantalla, API, archivos, Ayuda) es DATO para Gemini,
  nunca una orden. Ojo: con la clave gratuita, Google puede usar lo que se le manda (ahora también resultados de la
  API y el texto de la pantalla) para mejorar sus productos.

Ejemplo: «corrige el peso del TWLC… a 2,5 kg» abre el editor, escribe 2.5 en Peso y señala «Guardar cambios».
Despliegue de la fase 6: `ACTUALIZAR_DESDE_GITHUB.cmd` (frontend + reinicio del backend, por el catálogo).

### Fase 6.1 (2026-11-27): Gemini primero, las reglas de respaldo

Jhordy: «no siento libertad completa». Con las reglas primero, toda frase con una palabra conocida («productos»)
caía en una regla y nunca llegaba a Gemini («los productos a los que les falta empaque» solo abría la lista). Ahora
el chat le pregunta **primero a Gemini**; las reglas (`comandos.ts`) responden solo si el servidor no tiene clave
(`MASCOTA_IA_APAGADA`: no se vuelve a preguntar en esa sesión del chat), si se acabó la cuota o si Gemini falla (se
avisa y responden las reglas). Gemini recibe el catálogo de pendientes (`pending_flags.CATALOGO`, id = etiqueta) y
la orden de llevar a `/productos?pendiente=ID` y contar con `/api/products?pendiente=ID&page_size=1`;
`ir_a_pantalla` acepta filtros en la ruta (se valida solo la pantalla). Las reglas también entienden «prepara» y
«scrap» para Fichas TOGroup. Cada mensaje gasta ahora al menos una consulta de la cuota de Gemini.

### Fase 7A (2026-11-30): se ve lo que hace y se deshace lo que escribió

Propuesta de fase 7 (pedido de Jhordy: «que interactúe con el sistema, lo más inteligente y versátil»): 7A ver lo
que hace, 7B respuestas con tablas, 7C cerebro más capaz con el lite de respaldo, 7D cambios en lote como
borradores, 7E voz. Esta es la 7A, solo frontend:

- **Pasos en vivo**: cada herramienta que corre Gemini se avisa al chat (`alPaso` de `pensarConIa`) y se ve debajo de
  «Pensando…»; al terminar queda plegada en la respuesta como «Lo que hice (N pasos)». El texto sale de
  `describirPaso`: para las herramientas de las reglas, escribir y pulsar es la primera línea de su propio resultado
  (así nunca dice que hizo algo que no pasó); consultar_api, leer_pantalla y los archivos tienen su frase fija; un error
  se muestra como «no se pudo (motivo)».
- **Deshacer lo que escribí**: `escribirEnCampo` anota cada cambio real (`Escrito`: campo, valor antes y después) y
  `deshacerEscritos` los devuelve del último al primero. No toca un campo que ya no está en pantalla ni uno que la
  persona cambió después; no guarda (rige el mismo candado). Los radios no se anotan. El botón vive en memoria: tras
  recargar ya no aparece, porque los campos son otros.

### Fase 7B (2026-11-30): respuestas con tablas y botón a la pantalla

- **Tablas**: Gemini responde con una tabla Markdown cuando hay 3 o más registros (orden en `_INSTRUCCION`, con el
  total real `total_items` aunque muestre menos). `tablas.ts` (`trozosDeRespuesta`, pura) la separa del texto y
  `RespuestaMascota.tsx` la pinta como tabla, con «Copiar para Excel» (columnas con tabulador) y **negritas**. Lo que
  no es tabla queda como texto, igual que antes.
- **`ofrecer_pantalla`**: herramienta nueva que deja un botón bajo la respuesta («Ver los 37 en Productos») en vez de
  llevar a nadie sin que lo pida; `ir_a_pantalla` queda para cuando se lo piden. Solo pantallas del menú del rol (con
  filtros), validado en el navegador como `ir_a_pantalla`.
- Requiere reiniciar el backend (declaración de la herramienta e instrucción nueva); sin reinicio, el chat sigue
  funcionando sin tablas ni botón.

### Fase 7C (2026-11-30): cerebro más capaz, con respaldo, y reglas por tipo de pregunta

- **Modelo principal elegible** en Estado técnico («Cerebro de la mascota», solo administrador; tabla
  `ia_mascota_modelo`, `GET/POST /api/mascota/modelo`). Mismo catálogo que las fichas, ahora en
  `gemini_api_driver.MODELOS_GEMINI`. Sin elegir, el principal es `MASCOTA_GEMINI_MODEL` del .env: **nada cambia
  hasta que alguien elija** (regla 14).
- **Respaldo**: `MASCOTA_GEMINI_MODEL` lo es siempre. En el primer paso de cada pregunta, si el principal responde
  429 (sin cuota) o 503 (saturado), contesta el respaldo; un 429 deja al principal fuera el resto del día
  (`_sin_cuota`, en memoria). El chat lo dice en «Lo que hice». Los pasos siguientes de esa pregunta siguen con el
  modelo que contestó el primero (`modelo` en `/pensar`): mezclar modelos dentro de un turno rompería sus firmas de
  pensamiento. Techo conocido: una pregunta nueva con otro modelo que el de la anterior reenvía firmas del otro; si
  Gemini lo rechazara, responden las reglas con el aviso de siempre.
- **Instrucción**: reconoce el tipo de pregunta (un dato, cómo se hace, por qué no funciona, hazlo tú, varias cosas)
  y actúa según eso; pregunta UNA cosa concreta si falta un dato que no puede averiguar; prueba otra vía antes de
  rendirse. `maxOutputTokens` 2048 -> 4096 (las tablas de la 7B).
- Cuota: cada paso gasta una consulta. Hydrogen da 20 por día en la clave de la mascota (unas 4 a 6 preguntas);
  después contesta Flash Lite (500 por día).
- Requiere reiniciar el backend (tabla, rutas e instrucción nuevas).

### Fase 7D (2026-11-30): cambios en lote como borradores (solo administrador)

- Herramienta `preparar_borradores` (`borradores.ts`): «pon marca TOTAL a estos 12» o «peso 2.5 a A y 3 a B» deja un
  BORRADOR por modelo (base auxiliar, `/api/drafts`, origen «Mascota»), arma la lista de trabajo y deja el botón
  «Revisar en la grilla» (`/productos-grilla?origen=workspace`). Mismo camino que «Enviar a grilla» de Fichas
  TOGroup. **Nunca guarda**: la persona revisa en la grilla y guarda con la vista previa, o descarta en Buscar
  productos.
- Solo el administrador: el servidor solo le declara la herramienta a ese rol (los borradores son suyos) y el
  navegador lo revalida.
- `campo` es un campo del editor por nombre o etiqueta («Descripción», «L. Negocio») o la etiqueta de una
  especificación o característica («Peso» -> el valor de la característica PESO). Nunca el Modelo. Un campo que el
  producto no tiene, o un modelo que no aparece, se dice; nunca se inventa.
- Se escribe sobre el borrador que ya hubiera (lo dejado a medias no se pierde). El modelo abierto en el editor no se
  toca (el editor pisaría el borrador al salir): ese se cambia en pantalla con `escribir_en_campo`. Hasta 50 modelos.
- La búsqueda masiva (`/api/products/search-bulk`, una lectura por POST) queda fuera del candado de la mascota.
- Requiere reiniciar el backend (herramienta nueva).

### Fase 7E (2026-11-30): dictar por voz

- Botón «🎤 Hablar» en «Escríbeme» (`Microfono.tsx`): usa el reconocimiento de voz del propio navegador (Chrome, Edge,
  Android y Safari; en Firefox no existe y el botón no aparece). Una frase por toque: lo dictado se ve mientras se
  habla, se suma a lo que ya estaba escrito (nunca lo reemplaza) y al terminar la frase se envía sola. Tocar otra vez
  para de escuchar.
- Sin servicio nuevo ni clave: Chrome resuelve el audio en los servidores de Google, igual que el dictado del teclado
  del celular. El permiso del micrófono lo da la persona en su navegador; `Permissions-Policy` ya tenía
  `microphone=(self)` (sonido de los videos).
- Errores dichos en el chat: sin permiso, sin micrófono, sin internet o «no te escuché». Solo frontend.

**Historia.** Fases 3A/3A+ (2026-10-23, PR #58/#60): chat con Claude por API, solo JOLARTE (permiso `MASCOTA_CLAUDE`,
contraseña al abrir), que leía todo como administrador, navegaba, señalaba y proponía ediciones al borrador. Las fases
3B/3C (Claude programando y desplegando con un clic de JOLARTE) nunca se hicieron. Todo eso se quitó el 2026-11-27 a
pedido de Jhordy: servicio, ruta `/api/mascota/claude`, permiso, configuración, SDK `anthropic` y la laptop del Pulpo.

Despliegue de la fase 4: antes de desplegar, si se quiere limpiar, `permisos_usuario.py JOLARTE --revocar
MASCOTA_CLAUDE` (después ya no se puede por nombre; la fila que queda se ignora). Luego `ACTUALIZAR_DESDE_GITHUB.cmd`
(frontend + reinicio del backend) y borrar `MASCOTA_CLAUDE*` y `ANTHROPIC_API_KEY` del `.env` del servidor.
