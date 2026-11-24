# Google AI Studio como cerebro de las Fichas TOGroup (2026-11-24)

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

## Mapa (graphify, grafo de la rama)

- `AiStudioSeleniumDriver` ← `_crear_driver()` (import perezoso); usa `abrir_chrome()` (extraído del driver de
  Copilot, mismo comportamiento) y las excepciones `TogroupCopilot*` de siempre.
- `cerebro_activo()` ← `estado_bridge`, `abrir_perfil`, `_abrir_driver`, `_ia_configurada`, `_nombre_modelo_ia`,
  `opciones_cerebro`; → `history_db.get_ia_cerebro`.
- `_abrir_driver()` ← `_asegurar_driver_listo`, `abrir_perfil`; → `_settings_para_worker`, `_crear_driver`.
- `CerebroCard()` → `copilotCerebro()` / `copilotCambiarCerebro()` (`api/togroupPipeline.ts`).

Consultas: desde `GTG_GRAPHIFY` (tras actualizarlo a master), `graphify explain "AiStudioSeleniumDriver"`.

## Sin verificar todavía

- Flujo completo cola → varios modelos → respuesta aplicada con el perfil dedicado (no existe aún). Los selectores
  sí se confirmaron en AI Studio real: un envío de prueba inocuo, un adjunto de 1 px y el borrado de ese chat.
- El texto del aviso de cuota agotada (`_RE_LIMITE`) es deducido, nunca visto: si al agotarse dice otra cosa,
  sumarlo ahí. Ante cualquier fallo sin respuesta el driver corta a los 20 s en vez de esperar 480 s.
- La exportación muestra "SIN CONVERSACION ESPECIFICA" para chats de AI Studio (igual que Gemini API).
- Automatizar la interfaz web puede no gustarle a Google: usar una cuenta dedicada (la de calidad), no una personal.
