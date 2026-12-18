# Google AI Studio como cerebro de las Fichas TOGroup (2026-11-24)

## Por API (Gemini): el camino que funciona

Por navegador Google rechaza el Chrome automatizado (ver «Primer envío real» al final). La vía oficial es la API key
de AI Studio (`GEMINI_API_KEY`, ya en el `.env`), con `GeminiApiDriver` (sin navegador, conversaciones en
`DATA_DIR/gemini_chats`). En Estado técnico: **Google AI Studio por API (Gemini, gratis)**.

- **Límites gratuitos de la cuenta** (AI Studio → Límite de frecuencia, 2026-11-24): Gemini 4 Hydrogen / 3.x Flash
  5 por minuto y **20 por día**; Gemini 3.5 Flash Lite 15 por minuto y **500 por día**. Son por proyecto de Google.
- **Modelo**: lista desplegable en Estado técnico (visible con el cerebro Gemini), catálogo cerrado
  `MODELOS_GEMINI` (Flash Lite para horas pico, Hydrogen fuera de ellas), guardado en `ia_gemini_modelo`; sin elegir,
  `GEMINI_MODEL` del `.env` (por defecto `gemini-3.5-flash-lite`). El cambio vale desde el siguiente modelo enviado:
  `_abrir_driver` recrea el driver si cambió (sin navegador, es instantáneo).
- **Cadena de modelos** (2026-12-12, `GeminiApiDriver._generar`): responde el elegido y, si no puede, `MODELO_RESPALDO`
  (Flash Lite). Con Flash Lite elegido no cambia nada. Cuota DIARIA agotada (`_es_cuota_del_dia`, lee `quotaId` del
  429): pasa al instante y ese día no se le vuelve a preguntar (`_sin_cuota`, en memoria; el día es el del Pacífico,
  `_dia_cuota`). Límite por MINUTO: espera hasta 60 s. Saturado (503): un reintento de 15 s y solo esa ficha pasa al
  respaldo. La cola se pausa solo si fallan los dos. Cambiar de modelo a mitad de conversación es seguro: el historial
  guarda texto, no firmas de pensamiento. `perfil_copilot` guarda quién la escribió y la pantalla dice «Escrita por».
  Sin comprobar con Google: el texto exacto de `quotaId` al agotar el día; si fuera otro, espera 60 s y pasa igual.
- **Fichas a la vez** (2026-12-12): `GEMINI_COORDINATOR_WORKERS` en el `.env` (1 por defecto; recomendado 2, porque
  Hydrogen acepta 5 por minuto). Los que pasan de `COPILOT_COORDINATOR_WORKERS` son `solo_gemini`: con Copilot elegido
  quedan quietos y no reanudan conversaciones de Copilot. Los PDF se comprimen de a uno (`_compresion_lock`, 8 GB).
  Varias claves del mismo proyecto no suman cuota, y varios proyectos para sumarla van contra los términos de Google.
- **Prueba real 2026-12-12**: dos envíos a la vez a Hydrogen con la clave de las fichas, respuestas en 4 y 6 s.
- **Prueba real 2026-11-24**: Hydrogen y `gemini-flash-latest` respondieron 503 «high demand» tras 3 reintentos;
  Flash Lite respondió bien con imagen + PDF, y con `TT4506_UNIDO.pdf` comprimido (26,5 → 8 MB) dijo 34 páginas,
  TOTAL TT4506 y citó la última página. **Ficha real** de TAGLI215132 (prompt de producción de 26 mil caracteres +
  foto + manual): 4 veces 503 entre 11:26 y 11:49, a las 12:02 respondió en 6 s una ficha completa con las seis
  etiquetas, que el parser aceptó (`ResultadoFicha`); datos iguales a TOGroup y lo agregado (peso, interruptor de
  paleta, mango, llave) está en el manual. Los pedidos grandes son los primeros que Google corta en horas pico.
- **PDF > 13 MB** (`_UMBRAL_PDF_BYTES`) se achican EN MEMORIA (`comprimir_pdf`, pypdf + Pillow; el archivo en disco
  no se toca): primero sin pérdida, después fotos a 2000/1400/1000/800 px. Con los 8 `_UNIDO.pdf` de más de 13 MB
  del servidor (de 248): 5 entran (el de 162 MB queda en 12,2 MB sin pérdida); 3 no (190 páginas escaneadas, o una
  imagen que supera el tope anti-PDF-malicioso de pypdf de 75 MB) y se rechazan antes de enviar → Copilot.
- **Avance visible** (sin navegador no hay ventana que mirar): `GeminiApiDriver.paso` dice qué hace (comprimiendo,
  esperando la respuesta con el intento, reintento por saturación) y `estado_bridge` lo expone con los segundos en ese
  paso (`paso`, `paso_segundos`). Se ve en el estado del lote (junto al conteo listos / en curso / en cola / sin encolar
  / para revisar) y en la tarjeta de la IA. Un modelo «Sin encolar» no lo toma el coordinador: hay que encolarlo.
- **Auditorías**: se responden desde GTG.BIDATA o solas con `_FOTOS_EQUIPO.pdf` (`TOGROUP_AUTO_AUDITORIA_FOTOS`),
  reanudando la misma conversación (`DATA_DIR/gemini_chats`, que guarda los adjuntos ya comprimidos). Cada envío
  reenvía toda la conversación, así que los adjuntos previos cuentan para el tope de ~14 MB: si las fotos no entran,
  se rechazan antes de enviar y la auditoría vuelve a la persona.
- **429 o 503 que persisten** en el último modelo de la cadena (tras ~2,5 min de reintentos; al instante si es la cuota del día) pausan la cola igual que el límite de Copilot (el item
  queda para "Reintentar manualmente").
- **Conexión colgada** (2026-12-03): abrir la conexión espera 15 s (`_ESPERA_CONEXION_S`), no los 480 s de una respuesta,
  y se reintenta porque todavía no salió nada. Si no vuelve, pausa la cola. Caso real: `JX-232008-L` quedó de 17:45:55 a
  17:53:55 en `ConnectTimeout` y frenó otras 4 fichas. Una respuesta que no llega (`ReadTimeout`) sigue sin reintentarse.

## Por navegador (no sirve: Google lo bloquea)

Alternativa a Copilot (límite diario de chats, 2026-11-23) **por navegador**, no por API: la API gratuita tiene
límites más cortos que la interfaz web. Mismo esquema que Copilot: Chrome con un perfil DEDICADO automatizado con
Selenium, sesión de Google iniciada a mano una sola vez. Se elige en **Estado técnico → Cerebro de IA** (solo
administrador). Sin elegir nada, todo sigue con `AI_BRAIN` del `.env` (`copilot`): nada cambia hasta activarlo.

## Gratis: verificado 2026-11-24 (cuenta de calidad)

- Dashboard → Facturación: **"No hay una cuenta de facturación"**. Sin facturación no hay forma de generar cobros.
- Dashboard → Límite de frecuencia: **"Nivel gratuito"**. Menú de ajustes: "Condiciones del Servicio: Servicios no
  pagados" (Google puede usar lo enviado para mejorar sus productos: no mandar datos personales).
- La configuración del perfil se usa tal cual y sin costo: modelo **Gemini 4 Hydrogen** (`gemini-4-hydrogen`),
  **Thinking level High**, **Grounding with Google Search** encendido. AI Studio la guarda por perfil y por modelo
  (verificado: al volver a Hydrogen seguía en High; Flash arranca en Medium).
- Los archivos adjuntos se guardan en el Google Drive de la cuenta (15 GB gratis). Los chats borrados van a la
  papelera de Drive (30 días); los adjuntos no se borran solos: revisar el espacio de Drive de vez en cuando.

## Puesta en marcha (una vez)

1. Carpeta para el perfil, FUERA del repo y distinta de la de Copilot, p. ej. `C:\GTG_PERFILES\aistudio`.
2. `.env` del servidor: `AISTUDIO_CHROME_PROFILE_DIR=C:\GTG_PERFILES\aistudio` (opcional `AISTUDIO_MODEL`).
3. Iniciar sesión con un Chrome NORMAL sobre esa carpeta (Google a veces no deja iniciar sesión en un Chrome
   controlado por Selenium; con el normal sí, y la sesión queda en el perfil):

   ```powershell
   & "C:\Program Files\Google\Chrome\Application\chrome.exe" --user-data-dir="C:\GTG_PERFILES\aistudio" https://aistudio.google.com/prompts/new_chat
   ```

   En "Run settings": Gemini 4 Hydrogen, Thinking level High, Grounding with Google Search. Cerrar Chrome.
4. Reiniciar el backend (INICIAR lo corre Jhordy) para que lea el `.env`.
5. Estado técnico → Cerebro de IA → **Google AI Studio**. Con más de un worker, cada uno usa su perfil hermano
   (`aistudio_w1`, `aistudio_w2`...), cada uno con su sesión iniciada como en el paso 3.

## Cómo funciona

- `aistudio_selenium_driver.AiStudioSeleniumDriver`: mismo contrato (`CopilotDriverPort`) que el de Copilot.
  - Chat nuevo: `AISTUDIO_URL?model=AISTUDIO_MODEL`; si AI Studio está en **Chat temporal** lo apaga (un chat
    temporal no se guarda y sin URL propia no hay auditorías ni correcciones).
  - El texto va completo a la caja (`textarea`) por JS y se verifica igual al prompt antes de tocar **Run**; nunca
    Enter suelto (si el perfil tiene "Enter" como tecla de envío, mandaría a medias).
  - Fin de la respuesta: el botón Run deja de mostrar el ícono `progress_activity` y el texto queda estable. Se lee
    solo `ms-text-chunk` (nunca el razonamiento, `ms-thought-chunk`).
  - URL de la conversación: `https://aistudio.google.com/prompts/<id>`, aparece al terminar la primera respuesta
    (por eso su espera usa el margen de la respuesta, 480 s).
  - Adjuntos: `input[data-test-upload-file-input]`; listo cuando su tarjeta muestra el conteo de tokens.
  - Borrado al terminar: menú ⋮ → Delete → confirmar (papelera de Drive).
  - Se prefieren atributos `data-test*` e íconos a textos: la interfaz puede estar en otro idioma.
- `copilot_bridge_service`: `cerebro_activo()` (tabla `ia_cerebro`, si no `AI_BRAIN`), `cambiar_cerebro()`,
  `_abrir_driver()` (si el navegador abierto es de otro cerebro, lo cierra y abre el pedido). Una conversación se
  reanuda SIEMPRE con el cerebro de su URL (`_cerebro_de_url`): una auditoría de Copilot pendiente no se abre en AI
  Studio aunque se haya cambiado.
- API: `GET/POST /api/admin/copilot/cerebro` (solo administrador). Interfaz: `CerebroCard` en `StatusPage.tsx`.

## Mapa (graphify, grafo de master `a610919`, 2026-11-24)

- `_crear_driver()` → `SeleniumCopilotDriver` / `GeminiApiDriver` / `AiStudioSeleniumDriver` (imports perezosos),
  todos con el contrato `CopilotDriverPort` y las excepciones `TogroupCopilot*` de siempre. ← `_abrir_driver()`.
- `_abrir_driver()` ← `_asegurar_driver_listo`, `abrir_perfil`; recrea el driver si cambió `cerebro_activo()` o
  `modelo_gemini_activo()`; → `_settings_para_worker`, `_crear_driver`.
- `cerebro_activo()` → `history_db.get_ia_cerebro`; `modelo_gemini_activo()` → `history_db.get_ia_gemini_modelo`
  (← `_abrir_driver`, `opciones_cerebro`, `_nombre_modelo_ia`).
- `cambiar_modelo_gemini()` ← `copilot_cambiar_modelo_gemini()` (`POST /api/admin/copilot/cerebro/gemini-modelo`);
  → `set_ia_gemini_modelo`, `opciones_cerebro`.
- `GeminiApiDriver.adjuntar_archivo()` → `comprimir_pdf()` → `_achicar_imagen()`; suma los adjuntos del historial
  al tope `_LIMITE_ADJUNTOS_BYTES`. `_generar()`: reintentos, 429/503 → `TogroupCopilotLimiteDiarioError`.
- Avance visible: `GeminiApiDriver.paso` / `paso_desde` → `estado_bridge()` (`paso`, `paso_segundos`) →
  `CopilotCard()` y el estado del lote en `TogroupPipelinePage()`.
- Nombre de la IA en la interfaz: `useNombreIa()` (→ `copilotCerebro()`) ← `TogroupPipelinePage`,
  `TogroupResultadosLista`, `CopilotCard`, `FuentesReutilizablesCard`; `textoEstadoItem()` ← `TogroupPipelinePage`,
  `FuentesReutilizablesCard`. En el backend, `_nombre_modelo_ia()`.
- `CerebroCard()` (`StatusPage.tsx`) → `copilotCerebro()` / `copilotCambiarCerebro()` / `copilotCambiarModeloGemini()`.

Consultas: desde `GTG_GRAPHIFY` (tras actualizarlo a master), `graphify explain "useNombreIa"`, `explain "_crear_driver"`.

## Textos que todavía dicen «Copilot» fijo (medido 2026-11-24)

graphify mapea la estructura (quién llama a quién), no el texto de las cadenas: no sirve para encontrarlos. Lo que sí
da es la señal inversa: todo componente de Fichas TOGroup que NO cuelga de `useNombreIa()` (ni el backend de
`_nombre_modelo_ia()`) es candidato a tener el nombre escrito a mano. Medición por búsqueda de cadenas (sin
comentarios, nombres internos ni pruebas):

- **Frontend: 27 textos en 10 archivos** -- `TogroupResultadosLista.tsx` (7), `togroupPipelineShared.tsx` (7: los de
  `ESTADO_ITEM` ya se reemplazan al pintar con `textoEstadoItem()`; queda `advertenciaWorkers`),
  `TogroupPipelinePage.tsx` (4), `PlantillaPersonalizadaCard.tsx` (3), uno en `FotosFuentesPage.tsx`, `HelpPage.tsx`,
  `DescripcionesWspCard.tsx`, `FuentesPromptModal.tsx`, `PrepararConPlantillaPersonalizadaBoton.tsx`,
  `ReprocesarModal.tsx`.
- **Backend: ~31 mensajes que llegan a la interfaz** en `copilot_bridge_service.py` (25: errores de envío, navegador,
  candado) y `togroup_pipeline_service.py` (6, entre ellos la notificación «Copilot necesita auditoría: X» y la
  columna «Estado Copilot» del Excel exportado). Los de `copilot_selenium_driver.py` / `copilot_selectors.py` son
  propios de Copilot y están bien.
- Los estados internos `*_COPILOT` y los nombres de funciones/tablas (`copilot_*`) se quedan así a propósito: son
  datos guardados y contratos de la API; solo el TEXTO visible debe decir la IA elegida.

## Sin verificar todavía

- Flujo completo cola → varios modelos → respuesta aplicada con el perfil dedicado (no existe aún). Los selectores
  sí se confirmaron en AI Studio real: un envío de prueba inocuo, un adjunto de 1 px y el borrado de ese chat.
- El texto del aviso de cuota agotada (`_RE_LIMITE`) es deducido, nunca visto: si al agotarse dice otra cosa,
  sumarlo ahí. Ante cualquier fallo sin respuesta el driver corta a los 20 s en vez de esperar 480 s.
- La exportación muestra "SIN CONVERSACION ESPECIFICA" para chats de AI Studio (igual que Gemini API).
- Automatizar la interfaz web puede no gustarle a Google: usar una cuenta dedicada (la de calidad), no una personal.

## Primer envío real: «Permiso denegado» (2026-11-24) -- AI Studio por Selenium NO sirve

Confirmado el mismo día: en el Chrome automatizado un "hola" sin adjuntos también da «Permiso denegado»; la misma
cuenta en un Chrome normal responde. AI Studio rechaza el navegador automatizado. Cerebro en uso: Copilot.


TAGLI215132 desde el perfil dedicado: AI Studio contestó en el turno del modelo (`.model-error`) «Permiso denegado.
Verifica los permisos de tu cuenta y la configuración del proyecto.» y no guardó el chat. Lo mismo (misma cuenta,
`gemini-4-hydrogen`, chat no temporal, imagen + PDF) desde un Chrome normal respondió bien. La guía de Google
(`ai.google.dev/gemini-api/docs/troubleshoot-ai-studio`) lista, entre las causas de PERMISSION_DENIED, no pasar sus
controles de seguridad automáticos: la sospecha es el Chrome controlado por Selenium, sin demostrar. Nunca se
"disfraza" la automatización para esquivar esos controles. Desde ahora el driver lee `.model-error` y lo trata como
el aviso de límite: el item queda para "Reintentar manualmente" con el texto de AI Studio y la cola se pausa.
