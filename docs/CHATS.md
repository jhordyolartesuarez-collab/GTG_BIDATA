# Chats

Los chats del sistema con aspecto de WhatsApp (pedido de Jhordy, 2026-12-02). Eligió el **estilo 2 «GTG»** (tinta azul y
dorado) entre tres vistas previas. Los avisos del celular son otro tema: [[NOTIFICATIONS]].

## Qué chats hay

- **Packing** (`packing:P2026-88`): lo escriben ADMINISTRADOR y CONTROL_CALIDAD. MARKETING y GARANTIAS no lo ven.
- **Solicitud de repuestos** (`solicitud:39`): quien la pidió, los mencionados, el almacén y los administradores. Ver
  [[ALMACEN_REPUESTOS]].

Se abren donde siempre (el visor del packing y la pantalla de la solicitud) y además, juntos, en **`/chats`**.

## Partes

1. **Hecha (2026-12-02):** diseño nuevo, lista de chats y personalización por chat.
2. **Pendiente:** fotos y archivos, «Mi foto de fondo» y «Foto del chat». Antes hay que proponer un tamaño máximo.
3. **Pendiente:** reacciones, responder citando, reenviar, destacar, leído por, y tarjetas de modelo y de repuesto.

Fuera a propósito: stickers, llamadas, y borrar o editar mensajes (el chat es registro).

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

## Pantalla

`MarcoChat` (cabecera y colores), `Mensajes`, `CajaChat` y `PersonalizarChat` en `components/chat/`. Los usan
`ConversacionPacking` y `ChatSolicitud`; `ChatsPage` los junta.

- Dentro del visor el chat es siempre de noche, como el visor. En lo demás sigue el tema de la persona.
- `useAltoVisible`: con el teclado del celular abierto, la caja de escribir queda a la vista.
- `chat.css` va sin capa: gana a las utilidades de Tailwind. Un elemento con clase `chat-…` no se oculta con `hidden`.
- **Servidor sin reiniciar:** los chats siguen igual; `/chats` y «Personalizar chat» lo explican y el botón 💬 no sale.
