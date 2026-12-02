# Plan: mascota sin modo Claude, bot de texto con acceso a todo el sistema (2026-11-26)

Pedido de Jhordy: quitar el modo Claude de la mascota y que ella misma entienda lo que se le escribe, con acceso
a cada categoría y función del sistema, "como eran los bots antes de la IA". Estado: **fase 1 hecha (2026-11-27),
desplegada**. Lo que siguió (fases 5 a 7) está en docs/MASCOTA.md, que es el documento vigente.

## 1. Cómo entiende un bot sin IA

Un bot de antes no "entiende": **reconoce**. Se le programa una lista cerrada de intenciones y, para cada una, las
palabras que la delatan. Funciona por capas, cada una pocas líneas:

1. **Normalizar** el texto: minúsculas, sin tildes ni signos ("Llévame a CONTROL de packing!" → `llevame a control de packing`).
2. **Sacar los datos** con patrones: un modelo (`TWLC1256-SP-55`), un packing (`P2026-122`, "packing 122"), un caso
   ("caso 45"), un SKU, una marca o familia del catálogo.
3. **Elegir la intención** por palabras clave con puntaje: "llévame / abre / ir a" = navegar; "qué le falta / pendientes"
   = revisar un producto; "cuántos" = contar; "cambia / pon" = preparar una edición.
4. **Tolerar errores de tipeo**: comparar cada palabra con el vocabulario aceptando 1-2 letras de diferencia
   (distancia de Levenshtein, ~15 líneas).
5. **Preguntar lo que falta** ("¿De qué modelo?") y recordar el último modelo/packing nombrado o el de la pantalla.
6. **Si no reconoce nada, no inventa**: dice "No te entendí" y muestra lo que sí sabe hacer.

¿Es mucho código? El motor es chico (~150 líneas). Lo que crece es el **vocabulario**: cada forma nueva de pedir algo
es una línea más de sinónimos. En un sistema cerrado como este (≈25 pantallas, códigos con formato fijo) alcanza con
unas 30-40 intenciones. Lo que un bot así **no** hace: responder preguntas abiertas ("¿por qué este producto está mal
cargado?"), resumir textos largos o entender frases que nadie programó.

## 2. Decisiones de diseño

- **El cerebro nuevo vive en el frontend**: `frontend/src/components/mascota/comandos.ts`, función pura
  `entender(texto, contexto) → intención`, más `ejecutar(intención)`. Sin backend nuevo, sin clave de API, sin costo,
  respuesta instantánea.
- **Mismo poder que el usuario, nunca más.** Cada consulta usa la API que ya usan las pantallas (`api/products.ts`,
  `dashboard.ts`, `casos.ts`, `almacen.ts`, `history.ts`, `fotosFuentes.ts`) con la sesión de quien escribe: el servidor
  revalida cada permiso como siempre. Hoy el modo Claude lee como ADMINISTRADOR fijo (`_usuario()` en
  `mascota_claude_service.py`); con el bot, CONTROL_CALIDAD, MARKETING o SOLICITANTE ven solo lo suyo.
- **Pantallas**: `NAV_ITEMS` (`components/layout/navItems.ts`) con el mismo filtro de rol que `NavList`, más las
  subrutas con filtros que hoy describe `RUTAS` (se mueven al frontend). Una pantalla nueva en el menú queda
  disponible para el bot sin tocarlo; sus sinónimos se agregan en una línea.
- **Se conserva y se reutiliza**: `motor.guiar` (navegar y señalar en la pantalla), `abrirEnEditor` +
  `saveLocalChanges` (propuesta al borrador del editor), el panel `.mascota-chat` y lo escrito en sessionStorage.
- **Listas largas no se dibujan en el chat**: el bot lleva a la pantalla que ya las muestra, con los filtros puestos
  ("los de marca X con errores" → `/productos?marca=X&con_errores=true`).
- **Sin contraseña extra**: el modo Claude la pedía por su costo y alcance; el bot no hace nada que el usuario no
  pueda hacer con dos clics.

## 3. "Control total": qué significa aquí

| El bot hace solo | Lo termina un clic tuyo | Nunca |
|---|---|---|
| Ir a cualquier pantalla de tu rol, con filtros | Guardar un producto (vista previa + guardado de siempre) | Conciliar, forzar, desbloquear (CLAUDE.md §1) |
| Buscar un producto y decir qué le falta | Enviar una solicitud de repuestos, abrir/cerrar un caso | Tocar CI o inventar VIGENTE/AVANCE/FT.WEB |
| Contar pendientes, estado de un packing, casos, stock, historial | Registrar movimientos de kardex | Escribir en XLSM, ZK o `data/` por su cuenta |
| Señalar un botón o campo y explicarlo | | Hacer algo que tu rol no puede |
| Cargar un cambio en el borrador del editor y llevarte al campo | | Reiniciar o desplegar |

La columna del medio es la regla de CLAUDE.md §1 (paso explícito del usuario para todo cambio real), no un límite
del bot: el bot prepara y te deja frente al botón.

## 4. Fases (un PR cada una, contra master)

### Fase 1: quitar el modo Claude y estrenar el bot (navegar + productos)

Se borra (~1 650 líneas):
- `backend/app/services/mascota_claude_service.py`, `backend/app/api/routes/mascota.py` (y su `include_router` en
  `main.py`), `backend/tests/test_mascota_claude.py`.
- `MASCOTA_CLAUDE`, `MASCOTA_CLAUDE_MODELO`, `ANTHROPIC_API_KEY` de `core/config.py` (`extra="ignore"`: si quedan en
  el `.env` no rompen nada); `anthropic==1.12.1` de `requirements.txt` (nadie más lo usa).
- `MASCOTA_CLAUDE` de `permisos_service.PERMISOS` (`de_usuario` ya ignora permisos fuera del catálogo).
- `frontend/src/api/mascotaClaude.ts`, `components/mascota/pantalla.ts` (+ test): solo servían para mandarle la
  pantalla a Claude; para señalar basta `buscarElemento` del motor.
- En `motor.ts`: la laptop (`trabajar`) y la opción de menú "Modo Claude", que pasa a "Escríbeme" para todo el que
  tenga `MASCOTA`. El tipo `AccionClaude` pasa a `AccionMascota`.

Se crea / cambia:
- `ChatClaude.tsx` → `ChatMascota.tsx` (sin contraseña ni turnos al servidor) y `comandos.ts` con las intenciones
  de navegación (todas las pantallas del rol + editor/ficha/packing/caso/historial con su dato) y de producto
  ("busca X", "qué le falta a X", "ficha de X", "edita X").
- `comandos.test.ts`: tabla frase → intención (incluye tildes, mayúsculas, errores de tipeo y frases que NO debe
  entender).
- `OTORGAR_PERMISO_MASCOTA.cmd` sin la línea de `MASCOTA_CLAUDE`.

### Fase 2: consultas por categoría
Dashboard ("cuántos pendientes hay", "errores campo/valor"), Control Packing UL ("cómo va el packing 122", "qué
modelos faltan revisar en el 122"), Casos ("mis casos", "casos abiertos del 122", "caso 45"), Almacén ("stock del
repuesto X", "solicitudes pendientes", "kardex de X"), Historial ("último guardado de X", "qué guardó JSERNA hoy").
Cada respuesta: 1-3 frases con la cifra y un botón "Llévame" a la pantalla que lo muestra entero.

### Fase 3: preparar cambios por texto + conversación con memoria
- "Pon la aplicación de X en ..." / "cambia el peso de X a 2 kg" → carga en el borrador del editor (mismo camino que
  hoy usa "Revisar en el editor") y lleva al campo marcado. Solo campos del formulario del editor
  (`buildInitialForm`), nunca MODELO/SKU ni CI/CJ/CK/CL; el guardado revalida todo en el servidor como siempre.
- Contexto: "y su ficha?", "llévame ahí", "el siguiente" usan el último modelo/packing nombrado o el de la pantalla.

### Fase 4 (opcional): aprender de lo que no entendió
Guardar las frases no reconocidas (sin datos personales) para sumar sinónimos cada tanto. Decidir si vale la pena
después de usar las fases 1-3.

## 5. Despliegue y orden

1. **Antes** de desplegar la fase 1, mientras el permiso todavía existe en el catálogo:
   `permisos_usuario.py JOLARTE --revocar MASCOTA_CLAUDE` (después ya no se puede revocar por nombre; la fila
   quedaría huérfana, inofensiva).
2. Merge del PR + `ACTUALIZAR_DESDE_GITHUB.cmd` (frontend + reinicio del backend, porque se quita un router), fuera
   de horario.
3. Jhordy borra `MASCOTA_CLAUDE*` y `ANTHROPIC_API_KEY` del `.env` del servidor y, si la clave no se usa en otro
   lado, la revoca en la consola de Anthropic.
4. Actualizar en el mismo PR: `docs/MASCOTA.md` (las fases 3A/3A+/3B/3C pasan a historia), el párrafo de la mascota
   en CLAUDE.md §4 (la excepción "modo Claude que toca producción" deja de existir), `MANUAL_TECNICO` (tabla de
   permisos y `/api/mascota/claude`), `docs/INDEX.md` y la bitácora.
5. Verificación por fase: `comandos.test.ts` + pruebas de la mascota + `npm run typecheck`; backend solo en la fase 1
   (`pytest` de permisos y main). Nunca `npm run build` a mano.

## 6. Decisiones pendientes de Jhordy

1. **¿Abrir la mascota con bot a todo el equipo** (otorgar `MASCOTA` a MLUIS, QJOSEPH, JSERNA, EVENTURA...) o
   seguir piloto solo JOLARTE? Con el filtro por rol es seguro abrirla; recomiendo probar una semana solo JOLARTE.
2. **¿Que el bot pulse botones que no guardan nada** (abrir una pestaña, desplegar una sección)? Recomiendo que no:
   navegar con filtros ya cubre casi todo, y un clic automático mal dirigido es difícil de deshacer. Hoy señala.
3. **Nombre del botón**: "Escríbeme", "Pregúntame" u otro.

## 7. Riesgos

- **Frases no previstas**: el bot dirá "no te entendí" más que Claude. Se mitiga con la lista de sugerencias y la fase 4.
- **Se pierde** lo que solo Claude hacía: responder dudas sobre el código del proyecto (`buscar_en_proyecto`) y
  razonar sobre varios productos a la vez ("propón el peso de los que no lo tienen"). Quien lo necesite lo hace
  desde Claude Code, no desde la app.
- Al agregar una pantalla o un filtro nuevo hay que sumar su sinónimo en `comandos.ts` (graphify no ve cadenas: buscar
  con grep, ver CLAUDE.md §4).
