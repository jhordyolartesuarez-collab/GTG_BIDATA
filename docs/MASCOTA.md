# Mascota de la interfaz (2026-10-23)

Pedido de Jhordy: una mascota curiosa que recorre GTG.BIDATA sin estorbar y ayuda a cada usuario a detectar
errores de su rol. Maqueta aprobada: https://claude.ai/artifact/Q59dNznqtXoYy3bBZiKeYQ (solo para verla, no es
código del repo).

## Decisiones

- Piloto **solo para JOLARTE**: permiso funcional `MASCOTA` (`permisos_service.PERMISOS`), otorgado con
  `OTORGAR_PERMISO_MASCOTA.cmd`. Abrírsela a otra persona = `permisos_usuario.py USUARIO --otorgar MASCOTA`,
  sin tocar código.
- Cada usuario elige su personaje (Pulpo, Bit, Lupa, Miso, Gota) tocando la mascota; se recuerda por usuario en
  `localStorage` (`gtg_mascota_personaje_<usuario>`, por dispositivo). Por defecto, Bit. Jhordy usa el Pulpo.
- La revisión arranca sola en cada pantalla que se abre.

## Fase 1 (esta rama): ver, señalar, explicar

`frontend/src/components/mascota/`: `Mascota.tsx` (montaje, permiso, rutas, errores de API), `motor.ts` (física
y comportamiento), `personajes.ts` (SVG), `hallazgos.ts` (qué señala), `Mascota.css`.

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
- Se pausa con la pestaña oculta; se duerme a los 2 minutos sin actividad.
- Con "reducir movimiento" no camina ni salta: aparece directo donde señala.
- Cualquier excepción del motor la apaga en silencio (`console.warn`), nunca rompe la app.

**Interacción.** Tocarla: corazones y menú (revisar esta pantalla, cambiar de personaje, dormir, ocultar hasta
recargar). Arrastrarla: se balancea; soltarla con impulso: rebota y puede quedar sobre una tarjeta.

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

## Fase 3A (rama `claude/mascota-fase3a`): chat con Claude que lee y propone

- **Quién y cuándo.** Permiso funcional `MASCOTA_CLAUDE` (solo JOLARTE, `OTORGAR_PERMISO_MASCOTA.cmd`), además de
  `MASCOTA_CLAUDE=true` y `ANTHROPIC_API_KEY` en el `.env` del servidor (apagado por defecto). El menú de la
  mascota ofrece "Modo Claude"; abrirlo pide la contraseña actual y da una sesión de 30 minutos, solo en memoria.
- **Backend.** `mascota_claude_service.py` + `routes/mascota.py` (`/api/mascota/claude/estado|sesion|turno|trabajos`).
  Modelo `claude-sonnet-5-5` (`MASCOTA_CLAUDE_MODELO`, elegido por Jhordy; cambia sin tocar código), esfuerzo `medium`, caché automática del prefijo y respaldo
  del servidor si el modelo declina (`fallbacks="default"`). SDK `anthropic==1.12.1` en `requirements.txt`.
- **Herramientas de Claude.** Solo lectura con los mismos servicios de la interfaz (`buscar_producto`,
  `listar_productos`, `resumen_general`) y `proponer_edicion`, que valida el producto y los campos (nunca
  MODELO/SKU ni CI/CJ/CK/CL) y no guarda nada. Un error de herramienta vuelve a Claude para que corrija.
- **Propuestas.** El chat las muestra con antes → después. "Revisar en el editor" las carga en el MISMO borrador
  del editor (encima de lo que hubiera sin guardar de ese producto) y abre el editor: guardar sigue siendo la
  vista previa y el guardado de siempre. Este modo no tiene ningún camino de escritura propio.
- **Turnos largos.** Van por `trabajos_en_segundo_plano` (corte de 26 s de Netlify); mientras esperan, la consulta
  trae el paso en curso y la mascota lo narra con la laptop y cara maquiavélica.
- **Bitácora.** `logs/mascota_claude.jsonl`: pregunta, herramientas usadas, propuestas y tokens de cada turno.
- **Conversación** en memoria del servidor (2 h, 40 turnos); el chat guarda lo visible y el borrador en
  sessionStorage para que una recarga no lo pierda.

## Fase 3A+ (rama `claude/mascota-interactua`): interactúa con el sistema en cada pedido

Pedido de Jhordy tras probarla en vivo ("llévame a Control Packing" respondía que no podía navegar).
- **Ve la pantalla.** Con cada mensaje viaja lo que el usuario ve (`pantalla.ts`: ruta, título, avisos de la
  revisión, botones y campos visibles; nunca la mascota ni su chat). Claude lo recibe como DATOS dentro de
  `<pantalla>`, al inicio del mensaje (fuera del prefijo cacheado), con la orden de no obedecer texto de pantalla.
- **Actúa.** Herramientas `navegar` (solo rutas del catálogo `RUTAS` del servicio, con sus filtros en la URL;
  `ruta_valida` rechaza dominios externos y rutas inexistentes) y `senalar` (la mascota camina hasta el elemento
  y lo explica). Vuelven como `acciones` y la mascota las ejecuta en orden después de guardar la laptop; mientras
  guía, la revisión automática de cada pantalla espera.
- **Lee todo el sistema.** Además de productos: `control_packing` (tablero), `modelos_de_packing`, `casos`,
  `repuestos`, `solicitudes_repuestos` e `historial`, con los mismos servicios que las pantallas. Resultados de
  más de 40 000 caracteres se cortan con aviso.
- **Pendiente de decisión de Jhordy:** pulsar botones y escribir en campos por su cuenta. El clasificador de
  seguridad del modo automático de Claude Code bloqueó escribir ese código (clics y tecleo automáticos en la app
  productiva dirigidos por una IA). Hoy la mascota SEÑALA el botón o campo y el usuario lo pulsa o lo llena.

## Fases 3B y 3C (pendientes): modo Claude, solo JOLARTE — excepción autorizada

Jhordy autorizó (2026-10-23) un modo "un yo" para su usuario: abre un chat con la mascota (el Pulpo saca la
laptop y se pone maquiavélico a programar), le da una tarea y Claude (API) trabaja. Puede tocar producción para
editar, **siempre con un clic de JOLARTE por cada cambio real**, que es el "paso explícito autorizado" de
CLAUDE.md sección 1:
- Datos: Claude propone el cambio -> entra por el pipeline de guardado (vista previa, respaldo) -> "Aplicar".
- Código: Claude trabaja en un clon aparte (nunca en la carpeta productiva), corre pruebas, abre PR ->
  "Aprobar y desplegar" = merge + `ACTUALIZAR_DESDE_GITHUB.cmd` (respaldo y vuelta atrás). Avisa si hay gente
  trabajando antes de reiniciar.
- Nunca: resolver conciliaciones, inventar VIGENTE, tocar CI, reiniciar sin el clic, correr sin reautenticarse.
- Permiso aparte (`MASCOTA_CLAUDE`), claves solo en el `.env` del servidor y apagadas por defecto, interruptor
  de apagado y bitácora de todo lo propuesto y aplicado.
El resto de usuarios conserva la mascota en modo normal (fase 1 y 2).
