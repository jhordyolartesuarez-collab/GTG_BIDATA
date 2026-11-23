"""Registro único de selectores del bridge Selenium de Copilot (fase 2B).

Superficie real confirmada por el usuario (2026-09-02): M365 Copilot Chat
(`settings.COPILOT_URL`, por defecto `https://m365.cloud.microsoft/chat`),
Fluent UI de Microsoft. Cada selector de este archivo se verificó contra el
DOM real de esa página (inspección de solo lectura con claude-in-chrome,
sin enviar ningún mensaje ni tocar ninguna conversación existente) -- ninguno
es una suposición ni un selector genérico para "varias superficies".

Estrategia escalonada (encargo explícito), de mayor a menor preferencia:
  1. atributos estables: `id` o `aria-label` propios del elemento.
  2. semántico: `role` + nombre accesible (texto visible).
  3. CSS específico (clase propia de Fluent UI, ej. `fai-CopilotMessage`).
  4. XPath solo como último recurso -- únicamente donde Fluent UI no expone
     NI id NI aria-label NI clase propia: el menú de modelos, cuyos elementos
     interactivos se distinguen por texto visible y pueden variar de role.

Nunca se depende de: clases generadas dinámicamente (los hashes `r1f29ykk`,
`fai-bebop` etc. de Fluent UI SON estables entre cargas de la MISMA versión
pero no se usan acá porque cambian con cada build de Microsoft -- se
prefirió siempre `id`/`aria-label`/clase semántica `fai-*` documentada,
nunca esos hashes), posiciones absolutas, índices fijos, texto de
bienvenida, coordenadas de pantalla ni clics físicos.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Candidato:
    #: "css" o "xpath".
    estrategia: str
    valor: str


@dataclass(frozen=True)
class Selector:
    nombre: str
    proposito: str
    candidatos: tuple[Candidato, ...]
    #: Error descriptivo si NINGÚN candidato funciona -- nunca un traceback
    #: crudo de Selenium hacia el resto del sistema.
    error: str


CAJA_MENSAJE = Selector(
    nombre="caja_mensaje",
    proposito="Editor de texto donde se escribe el prompt antes de enviarlo.",
    candidatos=(
        Candidato("css", "#m365-chat-editor-target-element"),
        Candidato("css", '[aria-label="Enviar un mensaje a Copilot"][role="textbox"]'),
    ),
    error="No se encontró la caja de mensaje de Copilot -- ¿cambió la superficie o no cargó la página?",
)

#: OJO (verificado el 2026-09-03, primer envío real de PMST02B): este botón
#: NO EXISTE en el DOM mientras la caja de mensaje está VACÍA, ni siquiera
#: con un adjunto ya cargado -- Fluent UI lo monta recién cuando hay texto.
#: Por eso solo se busca DESPUÉS de escribir el prompt (ver
#: `copilot_selenium_driver.enviar_prompt`) y nunca como señal de que los
#: adjuntos terminaron de cargar.
BOTON_ENVIAR = Selector(
    nombre="boton_enviar",
    proposito="Botón que envía el prompt ya escrito en la caja de mensaje.",
    candidatos=(
        Candidato("css", 'button[aria-label="Enviar"]'),
    ),
    error="No se encontró el botón Enviar -- puede que la caja de mensaje esté vacía o el DOM haya cambiado.",
)

SELECTOR_MODELOS_BOTON = Selector(
    nombre="selector_modelos_boton",
    proposito='Botón "Selector de modelos" (muestra el modo actual, ej. "Automático") que abre el menú.',
    candidatos=(
        Candidato("css", "#gptModeSwitcher"),
        Candidato("css", 'button[aria-label="Selector de modelos"]'),
        # 2026-11-11 ("no se puede encontrar el selector de modelos"): ninguno
        # de los dos de arriba apareció. Sin acceso al DOM nuevo, se agregan
        # variantes del MISMO botón por atributo: id con "switcher/picker/
        # selector" de modelo y aria-label que nombra el modelo (modelo,
        # model). Un botón equivocado nunca envía: sin categoría "GPT" falla
        # el paso siguiente, y la elección exige el nombre exacto del modelo.
        Candidato(
            "css",
            '[id*="modeswitcher" i], [id*="modelswitcher" i], '
            '[id*="modelpicker" i], [id*="modelselector" i]',
        ),
        Candidato(
            "css",
            'button[aria-label*="model" i], [role="button"][aria-label*="model" i], '
            '[role="combobox"][aria-label*="model" i]',
        ),
    ),
    error="No se encontró el selector de modelos -- puede que Microsoft haya rediseñado la barra superior.",
)

#: Solo para el mensaje de error cuando `SELECTOR_MODELOS_BOTON` no aparece:
#: botones que abren un menú o un desplegable. Lista qué hay en pantalla para
#: corregir el selector con evidencia real, sin inspeccionar el DOM a mano.
BOTONES_CON_MENU_CSS = 'button[aria-haspopup], [role="combobox"], [role="button"][aria-haspopup]'

SELECTOR_MODELOS_SUBMENU_GPT = Selector(
    nombre="selector_modelos_submenu_gpt",
    proposito='Ítem "GPT" del menú de modelos, que abre el submenú con las variantes GPT.',
    candidatos=(
        # Único recurso viable: el ítem no tiene id/aria-label propios,
        # solo texto ("GPT" + descripción "OpenAI") -- ver docstring del
        # módulo, punto 4 de la estrategia escalonada.
        Candidato("xpath", '//*[@role="menuitem"][.//*[normalize-space()="GPT"]]'),
    ),
    error='No se encontró el submenú "GPT" dentro del selector de modelos -- puede que Microsoft haya renombrado u ocultado esa categoría.',
)


def opcion_modelo_objetivo(nombre_modelo: str) -> Selector:
    """Ítem del submenú GPT a seleccionar; la versión y el modo deben coincidir."""
    return Selector(
        nombre="opcion_modelo_objetivo",
        proposito=f'Ítem "{nombre_modelo}" dentro del submenú GPT.',
        candidatos=(
            Candidato(
                "xpath",
                '//*[@role="menuitemradio" or @role="menuitem" or @role="option"'
                ' or @role="radio" or self::button]',
            ),
        ),
        error=(
            f'No se encontró la opción exacta "{nombre_modelo}" en el selector GPT -- '
            'Microsoft pudo haber renombrado o retirado el modelo. '
            "No se elige otro modelo en silencio."
        ),
    )


def _normalizar_nombre_modelo(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto)
    texto = re.sub(r"^GPT\s*[-\u2010-\u2015\u2212]\s*", "GPT ", texto, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", texto).strip().casefold()


_SUFIJO_RAZONAMIENTO = " razonamiento profundo"
_PALABRAS_RAZONAMIENTO = {
    "think", "thinking", "deep", "deeper", "reasoning", "more", "longer",
    "pensar", "pensando", "pensamiento", "razonamiento", "razonar", "profundo", "profunda", "más", "mas",
}


def _es_mismo_modo_razonamiento(texto: str, nombre_modelo: str) -> bool:
    """Pedido 2026-10-28 ("la selección tiene que ser flexible"): Copilot
    renombra el modo de razonamiento cada tanto ("Razonamiento profundo",
    "Think", "Pensar"). El modelo (p. ej. "gpt 5.6 sol") tiene que coincidir
    EXACTO, y el resto tiene que ser SOLO palabras de razonamiento: así un
    calificativo distinto ("Respuesta rápida", "... Plus") nunca pasa. Solo
    aplica si lo configurado es un modo de razonamiento profundo."""
    esperado = _normalizar_nombre_modelo(nombre_modelo)
    if not esperado.endswith(_SUFIJO_RAZONAMIENTO):
        return False
    base = esperado[: -len(_SUFIJO_RAZONAMIENTO)]
    actual = _normalizar_nombre_modelo(texto)
    if not actual.startswith(base + " "):
        return False
    resto = set(re.findall(r"\w+", actual[len(base):]))
    return bool(resto) and resto <= _PALABRAS_RAZONAMIENTO


def coincide_opcion_modelo(texto: str, nombre_modelo: str) -> bool:
    """Compara el nombre completo, tolerando solo diferencias tipográficas.

    Un ítem real puede traer una descripción debajo del nombre o partirlo en
    dos líneas: se compara el texto entero y también sus 1-3 primeras líneas.
    Sigue siendo igualdad exacta del nombre, nunca "contiene"."""
    esperado = _normalizar_nombre_modelo(nombre_modelo)
    lineas = [linea for linea in texto.splitlines() if linea.strip()]
    candidatos = [texto] + [" ".join(lineas[:n]) for n in range(1, min(3, len(lineas)) + 1)]
    if any(_normalizar_nombre_modelo(c) == esperado for c in candidatos):
        return True
    # Flexible solo sobre el nombre (primera línea), nunca sobre la descripción.
    return bool(lineas) and _es_mismo_modo_razonamiento(lineas[0], nombre_modelo)


def coincide_modelo_seleccionado(texto: str, nombre_modelo: str) -> bool:
    """Acepta el texto completo o cualquier etiqueta del mismo modo de
    razonamiento (`Think`, y desde 2026-10-28 "GPT-5.6 Sol Pensar")."""
    if _normalizar_nombre_modelo(texto) == _normalizar_nombre_modelo(nombre_modelo):
        return True
    return _es_mismo_modo_razonamiento(texto, nombre_modelo)


MENSAJE_USUARIO_ULTIMO = Selector(
    nombre="mensaje_usuario_ultimo",
    proposito="Último mensaje ECO del usuario en la conversación (confirma que el envío se registró).",
    candidatos=(Candidato("css", ".fai-UserMessage"),),
    error="No se encontró ningún mensaje de usuario en la conversación tras enviar.",
)

MENSAJE_COPILOT_ULTIMO = Selector(
    nombre="mensaje_copilot_ultimo",
    proposito="Último turno de respuesta de Copilot (contenedor completo).",
    candidatos=(Candidato("css", ".fai-CopilotMessage"),),
    error="No se encontró ningún turno de respuesta de Copilot en la conversación.",
)

MENSAJE_COPILOT_CONTENIDO = Selector(
    nombre="mensaje_copilot_contenido",
    proposito="Texto del último turno de respuesta de Copilot.",
    candidatos=(Candidato("css", ".fai-CopilotMessage__content"),),
    error="El último turno de Copilot no tiene contenido de texto legible.",
)

#: Corrección 1 (fase 2B.1): dentro de `.fai-CopilotMessage__content` hay
#: exactamente 2 hijos cuando el modo "Razonamiento profundo" muestra su
#: resumen -- `div.scc-ChainOfThought.scc-BebopChainOfThought` (el bloque de
#: razonamiento colapsable, clases semánticas estables, no un hash de build)
#: y un `div` sin clase distintiva con la respuesta real. Este selector toma
#: el/los hijo(s) directo(s) que NO tienen esa clase -- así `crudo` nunca
#: incluye la línea de razonamiento en un envío nuevo (evidencia real,
#: inspección DOM de solo lectura del 2026-09-02: sin este selector, `.text`
#: del contenedor completo incluía "Razonamiento completado en N pasos").
#:
#: LÍMITE CONFIRMADO (fase 2B.2, envío real de PMST02B, 2026-09-03): esa
#: estructura de DOS HERMANOS **no siempre se da**. En el turno real
#: capturado, `.fai-CopilotMessage__content` tenía UN SOLO hijo `div` sin
#: clase y el `scc-ChainOfThought` estaba ANIDADO DENTRO de él -- así que
#: este selector lo encuentra igual y su `.text` sí incluye "Razonamiento
#: completado en 1 paso". Ningún selector de hijos directos puede separar un
#: bloque anidado, y restar texto a mano sobre el contenido real sería
#: frágil. Por eso la separación por DOM es un intento de mejor esfuerzo y la
#: defensa que de verdad garantiza el contrato es
#: `togroup_response_normalizer` (se aplicó de verdad en ese envío:
#: `normalizacion_reasoning_aplicada=1`). `respuesta_cruda_copilot` conserva
#: SIEMPRE el texto tal como se capturó, con la línea incluida.
MENSAJE_COPILOT_RESPUESTA_FINAL = Selector(
    nombre="mensaje_copilot_respuesta_final",
    proposito=(
        "Hijo directo de fai-CopilotMessage__content que NO es el bloque de "
        "razonamiento colapsable (scc-ChainOfThought) -- el texto de la "
        "respuesta real."
    ),
    candidatos=(
        Candidato("css", '.fai-CopilotMessage__content > div:not([class*="ChainOfThought"])'),
    ),
    # Si ningún hijo evita esa clase, se cae a leer el contenedor completo
    # (`MENSAJE_COPILOT_CONTENIDO`) y se confía en la red de seguridad de
    # `togroup_response_normalizer` -- nunca se lanza este error hacia arriba
    # como bloqueante (ver `copilot_selenium_driver.esperar_respuesta`).
    error="No se encontró un hijo de fai-CopilotMessage__content sin la clase ChainOfThought.",
)

#: --------------------------------------------------------------------------
#: Adjuntos. CONFIRMADOS CONTRA EL DOM REAL el 2026-09-03 (fase 2B.2, CUARTA
#: PARTE) con una carga real de `PMST02B_A.jpg` sobre el perfil dedicado:
#: `send_keys` sobre el input real, observación del DOM durante toda la carga
#: y retiro del adjunto -- sin escribir en la caja de mensaje y sin tocar
#: Enviar en ningún momento (evidencia: 0 `.fai-UserMessage`, caja vacía y URL
#: base antes y después). Sustituye el estado "NO CONFIRMADO" de la fase 2B.1,
#: donde estos cuatro no se podían observar sin un adjunto real presente.
#:
#: Secuencia observada (una sola carga, ~1,6 s de punta a punta):
#:   +0,00 s  contenedor `.fai-BebopLiteChatInput__attachments` vacío
#:   +0,38 s  se monta el andamiaje del chip, todavía sin nombre
#:   +0,79 s  chip con `aria-label="PMST02B_A.jpg"` + `[role="progressbar"]`
#:            dentro (clase `fx-Spinner`) + botón "Eliminar archivo adjunto
#:            PMST02B_A.jpg"
#:   +1,56 s  el `[role="progressbar"]` DESAPARECE y aparece la miniatura
#:            `<img>`; el chip y su botón Eliminar permanecen
#:
#: De ahí la estrategia de `esperar_adjuntos_listos`: "carga completa" NO
#: tiene un indicador propio -- se detecta por DESAPARICIÓN del indicador de
#: progreso DENTRO de un chip cuyo `aria-label` es el nombre exacto esperado
#: (ver `CHIP_ADJUNTO_POR_NOMBRE`/`INDICADOR_PROGRESO_ADJUNTO`).
#:
#: Nada de esto depende de las clases del chip (`ff9aae1f3d2d8683`,
#: `_6582ce29a6422613`...): son hashes de build de Fluent UI. Se usa
#: EXCLUSIVAMENTE `aria-label` y `role`, más la clase semántica documentada
#: `fai-BebopLiteChatInput__attachments` del contenedor.
#: --------------------------------------------------------------------------

BOTON_ADJUNTAR = Selector(
    nombre="boton_adjuntar",
    proposito='Botón "Agregar y administrar orígenes" que abre el menú de adjuntos.',
    candidatos=(Candidato("css", '[aria-label="Agregar y administrar orígenes"]'),),
    error="No se encontró el botón de adjuntar -- puede que Microsoft haya renombrado el menú de orígenes.",
)

INPUT_ARCHIVO_ADJUNTO = Selector(
    nombre="input_archivo_adjunto",
    proposito="input[type=file] real -- se usa con send_keys, nunca un diálogo nativo.",
    candidatos=(Candidato("css", "#upload-file-button"),),
    error="No se encontró el input de archivo de Copilot -- ¿cambió el DOM?",
)

#: Contenedor de los chips de adjuntos, junto a la caja de mensaje. Clase
#: semántica documentada de Fluent UI (no un hash de build). Se acota cada
#: chip a este contenedor para no confundirlo con un `aria-label` igual en
#: otra parte de la página.
CONTENEDOR_ADJUNTOS_CSS = ".fai-BebopLiteChatInput__attachments"


def _escapar_css(valor: str) -> str:
    """Escapa un nombre de archivo para incrustarlo en un selector de
    atributo entre comillas dobles. Un nombre real de esta feature nunca trae
    comillas ni barras invertidas (`togroup_attachment_service` ya exige que
    empiece por la clave del modelo y tenga una extensión de la lista), pero
    construir el selector sin escapar sería una inyección de selector."""
    return valor.replace("\\", "\\\\").replace('"', '\\"')


def chip_adjunto_por_nombre(nombre_archivo: str) -> Selector:
    """Chip del adjunto YA montado, identificado por el nombre EXACTO del
    archivo en su `aria-label` -- confirmado el 2026-09-03. Nunca por
    posición ni por "el primer chip": con imagen + manual hay dos, y cada uno
    debe confirmarse por su propio nombre."""
    valor = _escapar_css(nombre_archivo)
    return Selector(
        nombre="chip_adjunto_por_nombre",
        proposito=f'Chip del adjunto "{nombre_archivo}" dentro del contenedor de adjuntos.',
        candidatos=(
            Candidato("css", f'{CONTENEDOR_ADJUNTOS_CSS} [aria-label="{valor}"]'),
        ),
        error=f'El adjunto "{nombre_archivo}" no aparece en la lista de adjuntos de Copilot.',
    )


#: Pedido 2026-09-26 (cruce de información entre modelos): TODOS los botones
#: "Eliminar archivo adjunto <nombre>" presentes -- uno por chip, mismo
#: `aria-label` confirmado el 2026-09-03 que `boton_quitar_adjunto`. Sirve para
#: listar qué adjuntos hay realmente en el composer, no solo los esperados.
PREFIJO_QUITAR_ADJUNTO = "Eliminar archivo adjunto "
BOTONES_QUITAR_ADJUNTO = Selector(
    nombre="botones_quitar_adjunto",
    proposito="Todos los botones de quitar adjunto presentes en el composer.",
    candidatos=(Candidato("css", f'button[aria-label^="{PREFIJO_QUITAR_ADJUNTO}"]'),),
    error="No se encontraron botones de quitar adjunto.",
)


def boton_quitar_adjunto(nombre_archivo: str) -> Selector:
    """Botón "Eliminar archivo adjunto <nombre>" del chip -- `aria-label`
    propio por archivo, confirmado el 2026-09-03. Se usó realmente para
    retirar el adjunto de la inspección; el contenedor quedó vacío y no se
    envió ningún mensaje."""
    valor = _escapar_css(nombre_archivo)
    return Selector(
        nombre="boton_quitar_adjunto",
        proposito=f'Botón que retira el adjunto "{nombre_archivo}".',
        candidatos=(
            Candidato("css", f'button[aria-label="Eliminar archivo adjunto {valor}"]'),
        ),
        error=f'No se encontró el botón para quitar el adjunto "{nombre_archivo}".',
    )


#: Indicador de CARGA EN PROGRESO, dentro de un chip. `role="progressbar"` es
#: el atributo semántico (la clase `fx-Spinner` que lo acompaña es de Fluent
#: UI y no se usa). Su AUSENCIA dentro de un chip ya montado es la señal de
#: carga completa -- no existe un indicador positivo de "listo".
INDICADOR_PROGRESO_ADJUNTO = Selector(
    nombre="indicador_progreso_adjunto",
    proposito="Spinner de carga dentro del chip de un adjunto (mientras se sube).",
    candidatos=(Candidato("css", '[role="progressbar"]'),),
    error="",  # nunca se lanza: se consulta por presencia/ausencia, no se espera
)

#: Indicador de ERROR de carga. Control negativo verificado el 2026-09-03: en
#: una carga EXITOSA no hay ningún `[role="alert"]` CON TEXTO, ningún
#: `[aria-invalid]` y ninguna clase con "rror" en la barra de entrada. La
#: presencia SOLA del elemento no alcanza -- Fluent UI/React suelen montar de
#: forma permanente una región `role="alert"` vacía para lectores de pantalla
#: (hallazgo real, TG10911576, 2026-09-03: bloqueaba adjuntos buenos sin
#: ningún error visible en pantalla); `copilot_selenium_driver.hay_error_carga`
#: exige texto no vacío en el elemento antes de tratarlo como un error real.
#: SEGUNDO falso positivo confirmado (TG10911576, 2026-09-09): el mismo
#: `role="alert"` también lo usa Copilot para el disclaimer informativo de
#: OneDrive al subir desde el dispositivo (texto conocido en
#: `copilot_selenium_driver._AVISOS_BENIGNOS_CARGA`), que no es un rechazo.
#: `hay_error_carga` excluye ese texto puntual. Sigue sin observarse un
#: rechazo genuino de Copilot -- no se puede afirmar que el markup de un
#: error real sea exactamente este selector, solo que estos dos textos no
#: lo son.
INDICADOR_ERROR_ADJUNTO = Selector(
    nombre="indicador_error_adjunto",
    proposito="Aviso de error de Copilot en la barra de entrada (role=alert, con texto visible).",
    candidatos=(Candidato("css", '[role="alert"]'),),
    error="",  # nunca se lanza: se consulta por presencia/ausencia
)

#: --------------------------------------------------------------------------
#: Borrado de chats (fase 2026-09-15). Confirmado por inspección DOM de solo
#: lectura (`https://m365.cloud.microsoft/chat`, sesión real, sin borrar
#: nada): cada fila de la lista lateral de chats es un enlace cuyo `href`
#: termina en `/chat/conversation/{id}` -- se escopa SIEMPRE por ese id
#: (nunca "la primera fila" ni por texto de título: hay títulos truncados
#: repetidos). Al pasar el mouse sobre la fila aparece un botón "..." con
#: `aria-label="Más"` (Fluent UI no lo deja clickeable en reposo); su menú
#: tiene tres `role="menuitem"`: "Cambiar nombre", "Agregar al cuaderno",
#: "Eliminar". NO CONFIRMADO todavía si "Eliminar" pide un segundo clic de
#: confirmación -- deliberadamente no probado contra Copilot real para no
#: borrar un chat sin autorización explícita (ver
#: `SeleniumCopilotDriver.eliminar_chat`).
#: --------------------------------------------------------------------------


def fila_chat_por_id(id_conversacion: str) -> Selector:
    """Fila de la lista lateral de chats para una conversación específica,
    identificada por su id real -- nunca por posición ni por título."""
    valor = _escapar_css(id_conversacion)
    return Selector(
        nombre="fila_chat_por_id",
        proposito=f"Fila de la lista de chats para la conversación {id_conversacion}.",
        candidatos=(
            # 2026-10-19: el botón "Más" es HERMANO del `<a>`, no hijo (157
            # fallos "No se encontró el botón Más" en el log) -- la fila es el
            # padre directo del `<a>` (hoy `fui-SplitNavItem`). Se sube por XPath
            # desde el mismo `<a>` que el bot ya encontraba: el intento con
            # `div.fui-SplitNavItem:has(...)` no encontró la fila en la ventana
            # del bot (2 fallos 2026-10-19) aunque sí en un Chrome normal.
            Candidato("xpath", f'//a[contains(@href, "/chat/conversation/{valor}")]/..'),
        ),
        error=(
            f"No se encontró en la lista de chats la conversación {id_conversacion} -- puede que ya "
            "no aparezca en la lista o que Microsoft haya cambiado el DOM."
        ),
    )


BOTON_MAS_CHAT = Selector(
    nombre="boton_mas_chat",
    proposito='Botón "Más" (menú de opciones) de una fila de la lista de chats -- se busca DENTRO de la fila.',
    candidatos=(Candidato("css", 'button[aria-label="Más"]'),),
    error='No se encontró el botón "Más" en la fila del chat -- puede que Microsoft haya renombrado el menú.',
)

OPCION_ELIMINAR_CHAT = Selector(
    nombre="opcion_eliminar_chat",
    proposito='Ítem "Eliminar" del menú de opciones de un chat.',
    candidatos=(
        Candidato("xpath", '//*[@role="menuitem"][normalize-space()="Eliminar"]'),
    ),
    error='No se encontró la opción "Eliminar" en el menú del chat -- puede que Microsoft haya renombrado la acción.',
)


MENSAJE_COPILOT_ACCION_COPIAR = Selector(
    nombre="mensaje_copilot_accion_copiar",
    proposito=(
        'Botón "Copiar respuesta" en la barra de acciones del último turno -- señal PRIMARIA de que la '
        "generación terminó (Fluent UI solo la muestra sobre una respuesta ya completa)."
    ),
    candidatos=(Candidato("css", '.fai-CopilotMessage__actions button[aria-label="Copiar respuesta"]'),),
    error="El último turno de Copilot todavía no muestra la barra de acciones (sigue generándose).",
)


#: Aviso de límite diario de Copilot Chat. Texto CONFIRMADO en español (visto el
#: 2026-11-23, cuenta sin licencia de Microsoft 365 Copilot): "Has usado tu límite
#: diario de chats. Inténtelo de nuevo mañana." -- ocupa el lugar de la caja de
#: mensaje. El markup no se confirmó, por eso se busca por texto visible
#: (`copilot_selenium_driver.linea_aviso_limite_diario`), en minúsculas. La
#: variante en inglés NO se vio todavía: es la mejor aproximación.
TEXTOS_AVISO_LIMITE_DIARIO = ("límite diario de chats", "daily chat limit")
