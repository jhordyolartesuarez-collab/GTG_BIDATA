# Chats

Los chats del sistema con aspecto de WhatsApp (pedido de Jhordy, 2026-12-02). Eligió el **estilo 2 «GTG»** (tinta azul y
dorado) entre tres vistas previas. Los avisos del celular son otro tema: [[NOTIFICATIONS]].

## Qué chats hay

- **Packing** (`packing:P2026-88`): conversan todas las áreas que ven los packings, es decir, todos los roles menos SOLICITANTE
  (`ROLES_CHAT_PACKING`; 2026-12-19, pedido de Jhordy: antes MARKETING, GARANTIAS y OPERACIONES no tenían chat). Cada uno
  elige en «Mis avisos» qué le llega al celular. Las tarjetas de modelo, solo quien busca productos (`ROLES_PRODUCTOS`).
- **Solicitud de repuestos** (`solicitud:39`): quien la pidió, los mencionados, el almacén y los administradores. Ver
  [[ALMACEN_REPUESTOS]].

Se abren donde siempre (el visor del packing y la pantalla de la solicitud) y además, juntos, en **`/chats`**.

## Partes

1. **Hecha (2026-12-02):** diseño nuevo, lista de chats y personalización por chat.
2. **Hecha (2026-12-02):** fotos y archivos (10 MB cada uno, Jhordy lo aceptó), «Mi foto» de fondo y «Foto del chat».
3. **Hecha (2026-12-03):** reacciones, responder citando, reenviar, destacar, leído por, y tarjetas de modelo y de
   repuesto.

4. **Hecha (2026-12-18, pedido de Jhordy: «tal como WhatsApp»):** barra de opciones al dejar apretado, editar y
   eliminar. Ver abajo.

Fuera a propósito: stickers, llamadas, marcar varios mensajes a la vez y que un administrador borre lo de otro.

## Reglas

- **Lista** (`chats_service.listar`, `GET /api/mis-avisos/chats`): solo lectura. Quién ve qué solicitud lo decide
  `condicion_visibles`, la misma regla de la pantalla de solicitudes. Fijados primero; después, lo más reciente.
- **Sin leer:** mensajes de otros después de `chat_ajustes.leido_hasta`. Un chat que nunca se abrió cuenta solo los
  últimos 7 días. Los `EVENTO` (aprobada, entregada) no cuentan.
- **Personalizar** (`mis_avisos_service.personalizar`): color, fondo, letra, nombre y fijar. Cada persona ve lo suyo. El
  servidor guarda nombres («morado»), no colores: los traduce `frontend/src/components/chat/tema.ts`.
- **Tope de 500 mensajes:** se muestran los ÚLTIMOS 500. Antes eran los primeros, y los nuevos no se habrían visto.
- **Leer una solicitud** ahora también avisa al servidor (`useLeerChat`), igual que un packing.
- **Mascota:** no lee la pantalla `/chats` (`leerPantalla`); las conversaciones no viajan a Google.

## Fotos y archivos

- **Dónde se guardan:** el archivo, en `data\chat_adjuntos\` (junto a la base auxiliar, fuera de git); de qué mensaje es,
  en la tabla `chat_adjuntos`. **Hay que respaldar las dos cosas.** Enviado, no se cambia ni se borra (triggers).
- **Se sube y después se manda:** `chat_adjuntos_service.guardar` lo recibe y `enlazar` lo une al mensaje en la misma
  transacción. Solo vale lo que esa persona subió a ese chat. Lo subido y nunca mandado se borra al día siguiente.
- **Límites:** 10 MB por archivo, 10 por mensaje, y tipos de `EXTENSIONES` (nunca HTML, SVG ni programas). Con menos de
  5 GB libres en el disco no se acepta nada: ahí vive el Excel.
- **Fotos:** se vuelven a codificar (2560 px, sin la ubicación del celular) y llevan una miniatura. Para mandar una tal
  cual, se elige como «Documento»: llega byte a byte.
- **Quién ve:** `chats_service.exigir_acceso`, la misma regla del chat, en cada subida y en cada vista. Solo las fotos y
  los PDF verdaderos se abren; lo demás se descarga, para que nunca corra como página con la sesión de la persona.
- **En una línea** (`resumen`): «📷 2 fotos · texto», «📄 guía.pdf». Sale en la lista y en el aviso del celular.
- **Pantalla** (`useEnvioChat`): lo elegido se guarda en el equipo (IndexedDB) y sobrevive a recargar. Se sube al enviar;
  si falla, lo subido no se repite y el mensaje lleva siempre `cliente_id`: reintentar no lo duplica.
- Cámara: la de la app (`CameraCapture`); al llegar a 10 fotos se cierra sola. Para ver: `VisorImagen`.
- **Foto del chat y foto de fondo:** tabla `chat_imagenes`, por persona; nadie más las ve.

## Lo que se hace con un mensaje

El mensaje nunca cambia: todo se guarda aparte (`chat_mensajes_service`, que junta `completar` al leer un chat). En todo
hay que poder entrar al chat (`exigir_acceso`). Los `EVENTO` de una solicitud no se citan, reaccionan ni reenvían.

- **Responder:** `responde_a`, solo a un mensaje del mismo chat (`uno`). En una solicitud también avisa a quien se cita.
- **Reaccionar** (`reaccionar`, tabla `chat_reacciones`): una por persona, de 6 fijas. No avisa al celular. El pedido dice
  cuál queda (o ninguna): repetirlo no cambia nada.
- **Destacar** (`destacar`, tabla `chat_destacados`): es de cada uno. Se ven en `/chats`, solo los de chats que esa
  persona todavía ve (`chats_service.destacados`).
- **Reenviar** (`chats_service.reenviar`): exige entrar a los dos chats y sale como cualquier mensaje. Las fotos no se
  copian en disco: la fila nueva usa el archivo del original (`chat_adjuntos.archivo`, `copiar`). Un @ reenviado a una
  solicitud no se la abre a nadie.
- **Leído por** (`chats_service.leidos`): packing, los que conversan ahí; solicitud, quien la pidió, los mencionados, el
  almacén y los que escribieron. ✓ enviado, ✓✓ lo leyó alguien, ✓✓ azul lo leyeron todos.
- **Tarjetas** (`chat_tarjetas_service`): del navegador solo llega cuál es; el texto lo arma el servidor (`resolver`) y
  queda como estaba al mandarla, **sin stock** (cambia: se ve en el almacén). Modelo: solo para quien entra a los
  productos; si tiene varias filas en el ZK, muestra lo que es igual en todas. Solo lee.

## Barra de opciones, editar y eliminar (2026-12-18)

- **Dejar apretado** un mensaje (o su flechita, con el ratón) lo marca: la cabecera pasa a ser la barra de opciones
  (`BarraMensaje`, dibujada dentro de `.chat-marco` con `createPortal`) y encima del mensaje flotan las 6 reacciones.
  Barra: Responder, Destacar, Eliminar, Copiar, Reenviar y ⋮ (Info, Editar). Tocar otro mensaje lo marca a él; tocar
  fuera, la flecha o Esc quitan la marca. «Info.» (`InfoMensaje`) tiene la hora, las reacciones y el «leído por».
- **La fila del mensaje nunca cambia** (sigue siendo registro): `chat_mensajes_service.editar` guarda cada edición en
  `chat_ediciones` y `eliminar` una marca en `chat_eliminados`. Las dos tablas tienen triggers: no se cambian ni se
  borran. Todo se aplica al leer (`capas`, en `buscar` y `completar`).
- **Editar:** solo quien lo escribió y en los primeros 15 minutos (`EDITAR_HASTA`); sale «Editado» junto a la hora. No
  vuelve a avisar a nadie, ni a los que menciona.
- **Eliminar para todos:** solo lo propio y en unas 60 horas (`ELIMINAR_HASTA`). Queda «🚫 Se eliminó este mensaje»: el
  servidor ya no manda su texto, fotos, tarjeta, reacciones ni cita. No se cita, reacciona ni reenvía. **Para mí:**
  cualquier mensaje, también ese aviso; solo lo deja de ver quien lo pidió. Ninguno se deshace.
- Lo de un mensaje eliminado no se borra del disco (`chat_adjuntos` sigue con sus triggers): solo deja de mostrarse.
- **Servidor sin reiniciar:** no manda `eliminado`; la pantalla no ofrece Editar ni Eliminar.

## Menciones con @ (2026-12-04)

- En la caja de escribir, «@» sugiere a quién mencionar (`CajaChat`, `personas`); en el mensaje se resalta.
- **Packing:** se puede mencionar a quienes conversan en los packings (los mismos de `leidos`). Al mencionado le queda el
  aviso en la campana (`MENCION_CHAT`, en la misma transacción que el mensaje) y le llega al celular **aunque haya
  silenciado el chat**; no recibe además el aviso general del equipo (`push_equipo(tambien_excluir=…)`). Un @ reenviado
  no avisa. Un @ que no es de alguien del chat queda como texto.
- **Solicitud:** como antes (`almacen_repuestos_service._mencionar`): el mencionado además pasa a ver la solicitud.

## Pantalla

`MarcoChat` (cabecera y colores), `Mensajes`, `CajaChat`, `Adjuntar` y `PersonalizarChat` en `components/chat/`. Los usan
`ConversacionPacking` y `ChatSolicitud`; `ChatsPage` los junta.

- `Burbuja` (un mensaje), `MenuMensaje` (sus opciones y `Reenviar`), `Tarjetas` y `HojaChat` (la ventanita de abajo).
- Con el dedo (`useGestos`): dejar apretado abre el menú y arrastrar a la derecha responde. Con el ratón, la flechita.
- Dentro del visor el chat es siempre de noche, como el visor. En lo demás sigue el tema de la persona.
- `useAltoVisible`: con el teclado del celular abierto, la caja de escribir queda a la vista.
- `chat.css` va sin capa: gana a las utilidades de Tailwind. Un elemento con clase `chat-…` no se oculta con `hidden`.
- **Servidor sin reiniciar:** los chats siguen igual; `/chats` y «Personalizar chat» lo explican y el botón 💬 no sale.
  Sin la parte 2 (`foto` no viene en los ajustes) no se ofrece adjuntar ni elegir fotos. Sin la parte 3 (`leidos` no
  viene con los mensajes) solo se leen: sin menú ni tarjetas.
