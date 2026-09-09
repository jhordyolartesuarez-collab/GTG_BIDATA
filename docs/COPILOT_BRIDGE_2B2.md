# Bridge de Copilot — Fase 2B.2 (2026-09-03)

Cierra el ciclo completo *fuentes → snapshot → chat nuevo → adjuntos → carga
completa → prompt v2 → un solo envío → URL específica → respuesta →
parser → auditoría o ficha → persistencia → grilla → exportación*, con el
primer envío real de **PMST02B**.

Documento hermano de `COPILOT_BRIDGE.md` (fases 2B/2B.1): acá solo está lo
que cambió o se confirmó en este corte.

---

## 1. Lo que se confirmó contra el DOM real (CUARTA PARTE)

Los cuatro selectores de adjuntos que la fase 2B.1 dejó como **NO
CONFIRMADOS** se verificaron el 2026-09-03 con una carga REAL de
`PMST02B_A.jpg` sobre el perfil dedicado: `send_keys` sobre el `input[type=file]`
real, observación del DOM durante toda la carga, y retiro del adjunto.
Nunca se escribió en la caja de mensaje y nunca se tocó Enviar (evidencia al
terminar: 0 `.fai-UserMessage`, caja vacía, URL base).

Secuencia observada (~1,6 s de punta a punta):

| t | DOM |
|---|-----|
| +0,00 s | `.fai-BebopLiteChatInput__attachments` vacío |
| +0,38 s | se monta el andamiaje del chip, todavía sin nombre |
| +0,79 s | chip `[aria-label="PMST02B_A.jpg"]` + `[role="progressbar"]` dentro + botón `[aria-label="Eliminar archivo adjunto PMST02B_A.jpg"]` |
| +1,56 s | el `[role="progressbar"]` **desaparece** y aparece la miniatura `<img>`; el chip y su botón permanecen |

Selectores confirmados, todos por `aria-label`/`role` (nunca por las clases
`ff9aae1f3d2d8683`, `_6582ce29a6422613`… que son hashes de build):

| Qué | Selector |
|-----|----------|
| Contenedor | `.fai-BebopLiteChatInput__attachments` |
| Chip / nombre mostrado | `<contenedor> [aria-label="<nombre exacto>"]` |
| Carga en progreso | `[role="progressbar"]` **dentro del chip** |
| Carga completa | **ausencia** del anterior dentro de un chip ya montado |
| Error de carga | `[role="alert"]` |
| Quitar adjunto | `button[aria-label="Eliminar archivo adjunto <nombre>"]` |

**No existe un indicador positivo de "listo"**: la carga completa solo se
puede detectar por desaparición del indicador de progreso. Por eso
`esperar_adjuntos_listos` exige las cinco condiciones juntas:

1. el chip existe con `aria-label` == el nombre EXACTO esperado;
2. no queda ningún `[role="progressbar"]` dentro de ese chip;
3. no hay ningún `[role="alert"]` en la página;
4. lo anterior se mantiene durante `_ESTABILIDAD_ADJUNTO_S` (1,0 s; el
   spinner real vivió ~0,8 s);
5. la caja de mensaje sigue presente;

todo dentro de `COPILOT_ATTACHMENT_UPLOAD_TIMEOUT_SECONDS`.

`hay_error_carga` usa `[role="alert"]` con un **control negativo verificado**:
en una carga exitosa no hay ninguno, ni `[aria-invalid]`, ni clases con
"rror" en la barra de entrada — así que no puede bloquear un envío bueno. Un
fallo REAL de carga no se pudo provocar de forma segura, y eso se documenta
en vez de afirmar que el markup del error es ése.

### El botón Enviar NO sirve como señal de adjunto listo

Hallazgo del primer envío real: en un chat NUEVO,
`button[aria-label="Enviar"]` **no existe en el DOM mientras la caja de
mensaje está vacía**, ni siquiera con el adjunto ya cargado — Fluent UI lo
monta recién cuando hay texto.

La primera versión de esta fase lo exigía dentro de
`esperar_adjuntos_listos` (punto 5 del encargo, "botón Enviar habilitado") y
eso bloqueó el envío con el adjunto perfectamente cargado:
`ERROR: Los adjuntos están cargados pero el botón Enviar no está disponible`.
Nada se envió (`copilot_intentos=0`, sin token, sin `chat_url`) porque el
fallo ocurrió **antes** del punto de no retorno.

La comprobación del botón se movió a donde sí corresponde:
`enviar_prompt`, **después** de escribir el texto y **antes** del clic, donde
además verifica que no esté deshabilitado (`is_enabled()` y
`aria-disabled`). Ahí su aparición confirma de paso que el `insertText`
surtió efecto.

---

## 2. Prevención absoluta de envíos duplicados (QUINTA PARTE)

`verificar_apto_para_envio` rechaza **cualquier** rastro de un envío
anterior, no solo el estado actual. Los cuatro son independientes a
propósito — un fallo raro podría dejar uno sin los otros, y cualquiera por
sí solo significa que un mensaje ya pudo haber salido:

- `copilot_intentos > 0`
- `copilot_execution_token` (columna nueva de esta fase)
- `copilot_chat_url`
- `respuesta_cruda_copilot`

Ninguno se limpia nunca, así que el chequeo no caduca. Corre en los DOS
caminos: el envío manual (`iniciar_envio`) y el coordinador
(`procesar_siguiente_de_cola`, además del filtro SQL equivalente).

**Punto de no retorno**: el token (`uuid4().hex`) y el incremento de
`copilot_intentos` se persisten JUNTOS, en una sola escritura, ANTES del
clic. El orden inverso dejaría un envío real sin rastro. Si el proceso
muriera en el clic mismo, el rastro ya está en disco.

La interfaz expone solo la PRESENCIA del token (`copilot_envio_registrado`),
nunca su valor.

---

## 3. Plantilla por item, no global (SEGUNDA PARTE)

`PROMPT_TEMPLATE_VERSION_ACTUAL` **sigue en `v1`**: subirla cambiaría de
golpe el prompt de todos los items históricos ya preparados.

La activación de v2 es por item, con
`POST .../items/{codigo}/preparar {"version":"v2"}` →
`pipeline.repreparar_con_version`, que recalcula `fuentes_json` y fija
`prompt_version` de UN item. Rechaza (409 `TOGROUP_PROMPT_VERSION_INVALIDA`)
cualquier item que no esté en ESPERANDO_COPILOT o que ya tenga un rastro de
envío — es la regla que protege a TAC0501: cambiarle la plantilla
reescribiría la evidencia de qué se le mandó.

**El prompt v1 anterior no se pierde ni hace falta guardarlo**:
`fuentes_json` + `TEMPLATE_V1` (que nunca se borra) lo reconstruyen byte a
byte con `construir_prompt_determinista(..., version="v1")`. El texto del
prompt nunca se almacenó: siempre se recalcula.

### `PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA = "v2"`

Barrera nueva, distinta de la versión activa: es la única plantilla que se
acepta para ENVIAR. Como todo item histórico está preparado con v1, quedan
excluidos **por construcción**, además del `copilot_queue_enabled=0` que ya
tenían. La exige la consulta de la cola *y* el envío manual, así que
"ningún item histórico se envía" vale para los dos caminos. Visible en
`GET /api/admin/copilot/status` (`cola_prompt_version_autorizada`).

---

## 4. Snapshot de fuentes y adjuntos (TERCERA PARTE)

`construir_snapshot_adjuntos` registra modelo, código ingresado,
`prompt_version`, fecha de preparación, `manual_disponible`, y por archivo:
nombre, ruta RELATIVA (nunca la absoluta del servidor), tipo, extensión,
tamaño, mtime, SHA-256, regla de selección y `estado_carga: PENDIENTE`.

`manual_disponible: false` queda registrado como un HECHO: la ausencia del
manual no es un descuido. Nunca se genera un PDF vacío, nunca se toma el de
otro modelo, y el prompt v2 lo declara con la frase exacta
**MANUAL NO DISPONIBLE**.

Protección TOCTOU: `verificar_adjunto_sin_cambios` vuelve a leer
tamaño/mtime/SHA-256 justo antes de CADA subida. Si algo cambió, no se sube
y no se hace clic en Enviar.

`construir_fuentes` ahora calcula además el SHA-256 de imagen y manual, para
que el panel de fuentes sea auditable ANTES de cualquier envío. La interfaz
muestra solo un prefijo de 12 caracteres, nunca el hash completo.

---

## 5. El bloque de razonamiento: por qué el normalizador es la defensa real

La fase 2B.1 observó `.fai-CopilotMessage__content` con DOS hijos: el
`scc-ChainOfThought` y un `div` sin clase con la respuesta, y
`MENSAJE_COPILOT_RESPUESTA_FINAL` excluía el primero.

En el turno real capturado el 2026-09-03 esa estructura **no se dio**:
`__content` tenía UN SOLO hijo `div` sin clase, con el `scc-ChainOfThought`
**anidado dentro**. Ningún selector de hijos directos puede separar un
bloque anidado, y restar texto a mano sobre el contenido real sería frágil.

Resultado: el texto llegó con `Razonamiento completado en 1 paso` al frente,
y `togroup_response_normalizer` lo retiró
(`normalizacion_reasoning_aplicada = 1`). El parser reconoció la AUDITORIA
sin problemas.

Conclusión operativa: **la separación por DOM es mejor esfuerzo; la garantía
del contrato es el normalizador**. `respuesta_cruda_copilot` conserva
siempre el texto tal como se capturó, con la línea incluida.

---

## 6. Exportación XLSX (UNDÉCIMA PARTE)

18 columnas independientes, una por dato, definidas en `_EXPORT_COLUMNAS`:

`Codigo ingresado · SKU · Modelo · Descripcion · Estado scraping · Estado
Copilot · Especificaciones · Aplicacion · Recomendacion · Observacion ·
Accesorios · Empaque · Medida · Peso · Auditoria pendiente · Error · Prompt
version · Chat ID`

- Texto plano y COMPLETO (el truncado es solo visual, en la grilla).
- Medida y peso salen del Excel de TOGroup, nunca de Copilot.
- **Chat ID** es solo el UUID de `/chat/conversation/{uuid}`, nunca la URL ni
  credenciales. Una URL base (como la de TAC0501, anterior a la corrección 2)
  se exporta como `SIN CONVERSACION ESPECIFICA` en vez de algo que parezca un
  identificador.

---

## 7. Coordinador

Se encendió (`COPILOT_COORDINATOR_ENABLED=true`) recién después de comprobar
que la cola elegible estaba VACÍA. Sigue exigiendo, por item y a la vez:
`copilot_queue_enabled=1`, `prompt_version` == la autorizada,
`prompt_preparado=1`, `fuentes_json` no nulo, `copilot_intentos=0`,
`copilot_execution_token IS NULL`, y lote no cancelado ni interrumpido.

Una auditoría pendiente **no bloquea el coordinador**: libera el lock del
navegador y el coordinador busca el siguiente item habilitado. Si no hay
ninguno, queda sin trabajo — eso no es un error.

---

## 8. Archivos

| Archivo | Cambio |
|---|---|
| `copilot_selectors.py` | 4 selectores de adjuntos CONFIRMADOS; `chip_adjunto_por_nombre`/`boton_quitar_adjunto` (escapan el nombre); límite documentado de `BOTON_ENVIAR` y de la separación por DOM |
| `copilot_selenium_driver.py` | `esperar_adjuntos_listos` real; `quitar_adjunto`; `hay_error_carga` real; `enviar_prompt` verifica texto escrito + botón habilitado antes del clic |
| `copilot_bridge_service.py` | `verificar_apto_para_envio`; token en el punto de no retorno; barrera de versión; snapshot enriquecido |
| `togroup_pipeline_service.py` | `preparar_fuentes_y_prompt(version=)`; `repreparar_con_version`; SHA-256 en fuentes; exportación de 18 columnas |
| `togroup_prompt_templates.py` | `PROMPT_TEMPLATE_VERSIONES`, `PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA` |
| `history_db.py` | columna `copilot_execution_token` + filtros de cola |
| `exceptions.py` | `TogroupPromptVersionInvalidaError`, `TogroupCopilotEnvioDuplicadoError` |
| `api/routes/togroup_pipeline.py` | `POST .../items/{codigo}/preparar` |
| `TogroupPipelinePage.tsx` | botón "Preparar con plantilla vN"; envío solo con la versión autorizada; aviso de envío ya registrado; prefijo de hash en fuentes |
