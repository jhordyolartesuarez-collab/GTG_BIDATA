# OT en Garantías desde Control Packing

Objetivo (pedido de Jhordy, 2026-12-01): que una observación de un packing se convierta en una **Orden de Trabajo
real en Garantías** (el PHP de la LAN, `GARANTIAS_URL`), con el usuario de Garantías de quien la crea.
Reemplaza al "caso" de GTG: el único estado que cuenta es el de la OT en Garantías. Maquetas aprobadas:
artefacto «OT desde Control Packing» (5 vistas).

## Decisiones

- El formulario es el de Garantías. La persona solo llena **Codigo** (el SKU), **Cantidad** y **Problema**.
- Fijos: origen **sin elegir** (0, como las OT de Calidad del equipo), estado **Abierto** (1), vendedor **Yban Cordova** (43) y técnico sin elegir.
- Cliente por la empresa del packing (columna EMP de importaciones; las carpetas son `P2026-NN`): **SF** = RUC 20505172419 (SAFARI IMPORT S.A.C) e **IE** = RUC 20509622451
  (IMPORT EXPORT SAFARI S.A.C.). Razón social, dirección y contacto los trae Garantías.
  Si importaciones no lo dice (2026-12-18, pedido de Jhordy), el formulario pide elegir SF o IE y `crear` recibe
  `empresa`. Si importaciones sí lo dice, manda importaciones y lo elegido no cuenta.
  Contacto: el que el formulario deja elegido (el marcado `selected`, o si no hay, el primero de la lista).
  Decidido por Jhordy el 2026-12-01: también para IE, aunque exista el contacto «calidad».
- **Sin Documento**, como las del equipo (con origen Calidad, Garantías desactiva ese campo). El packing va
  en el Problema («Packing 2026-86: …») y en el Comentario Antes 1.
- Todas las fotos de la evidencia van en **un collage en Imagen Antes 1**, y los videos en VIDEOS (hasta 10).
- Cada persona guarda con **su propio usuario de Garantías**, porque Garantías toma el creador de la sesión. Su
  contraseña se guarda cifrada en GTG (opción 2 elegida).

## Cómo guarda Garantías (leído de su JS, solo lectura)

| Paso | Petición | Respuesta |
|---|---|---|
| Entrar | POST `php/login.php` (usuario, password, submit=Ingresar) | 302 a `../inicio.php`; si falla, a `index.php?ps=error` |
| Código | GET `php/mostrar-producto.php?sku=` | JSON `{descripcion, Marca, modelo}`; `descripcion` null = no existe |
| Contacto | GET `php/buscar-contacto.php?CodCli=RUC…` | `<option>` en HTML; vale la marcada `selected`, o si no la primera |
| Crear | GET `php/nuevo-OrdenTrabajo.php` (17 parámetros, ver `parametros_ot`) | `"3121"` = número; `"NOGRAVAR"` = documento con OT |
| Fotos/videos | POST multipart `php/recibirImg.php` (`IDOTFI` = OT con 10 dígitos) | nada útil |
| Comprobar | GET `php/impri-imgOT.php?ITK=` | JSON; `ImgNomAnt1` no nulo = collage guardado |

No hay token anti-CSRF. Repuestos, mano de obra y servicios de terceros van uno por uno en otros GET; GTG no los
manda, porque los cotiza el técnico.

## Lo que hay (rama `claude/ot-garantias`)

- `backend/app/services/garantias_ot_service.py`: `crear_ot()` con los pasos de arriba y `collage()`. **Nunca
  reintenta**, para no duplicar la OT. Si la OT se creó y lo que sigue falla, devuelve el número con un aviso.
- `backend/scripts/ot_prueba_garantias.py`: sin `--enviar` es un ensayo que no se conecta a Garantías. Con
  `--enviar` pide usuario y contraseña con getpass y la palabra CONFIRMAR, y crea UNA OT real.
- `backend/tests/test_garantias_ot_service.py`: prueba contra un Garantías simulado, nunca el real.

## OT de prueba: OT3114 (2026-12-01, la creó Jhordy con su usuario y la anuló)

Leída después, solo lectura, desde `OrdenTrabajoV.php`, `impri-imgOT.php` y el listado:
- Fecha, Abierto, vendedor Yban Cordova, RUC 20505172419 / SAFARI IMPORT S.A.C, contacto «celular de reporte»,
  código 11150 con su descripción y cantidad 1: todo igual que en las OT de Calidad hechas a mano (3107, 3104…).
- El Problema llegó intacto, con comillas y tilde: `Packing SF-86: PRUEBA GTG, anular: disco de 4 1/2" con tilde ñ`.
- El collage quedó en Imagen Antes 1 (`0000003114A1collage.jpg`, 710 KB) con su comentario y la tilde bien.
- Los dos videos quedaron completos, del mismo tamaño byte a byte: uno de 5,2 MB y otro de 320 KB. Hasta
  5,2 MB no hay límite. Garantías guarda `CantVidOT` como «3 » (el siguiente hueco libre).
- **Diferencia con las OT hechas a mano:** las de Calidad del equipo (3107, 3104, 3097, 3090, 3089) se guardan
  con Origen **0** (sin elegir) y Documento vacío. La de prueba se guardó con Origen 3 (Calidad), pero la página
  de la OT no tiene la opción Calidad, así que no la muestra y el Documento aparece como «0000000000».
  **Decidido por Jhordy (2026-12-01): sin origen, igual que el equipo.**
- No se pudo ver el usuario creador en estas páginas; lo confirma Jhordy en Garantías.

## Fase 2: en la web (PR #150, desplegada y encendida el 2026-12-01)

- Botón **Crear OT en Garantías** en la hoja de revisión de un modelo con ⚠ Observación (los casos se quitaron el
  2026-12-01). Abre «Nueva Orden de Trabajo» con el diseño A que eligió Jhordy («Formulario de Garantías»): ventana
  centrada sobre la hoja (pantalla completa en el celular); a la izquierda Cliente y Producto, con lo fijo en gris
  (fecha, estado, vendedor, RUC, razón social, descripción de ZK) y lo que se llena con borde azul (Código, Cantidad,
  Problema); a la derecha la evidencia (collage + videos); abajo a nombre de quién sale y Cancelar / Crear OT. Pide
  confirmación antes de crear; al terminar muestra el número de OT en grande.
- «Tu usuario de Garantías» va dentro de esa misma ventana (sin pantalla aparte): se prueba entrando una vez a
  Garantías y recién ahí se guarda, con la contraseña cifrada (Fernet, `GARANTIAS_CLAVE_CIFRADO`). El servidor nunca
  la devuelve. Si Garantías la rechaza al crear, queda RECHAZADA y se pide de nuevo.
- `ot_packing_service.py` + `/api/ot-packing` (solo GET/POST): crear registra el pedido en `ot_packing` y lo manda en
  segundo plano (el proxy de Netlify corta a ~26 s); la pantalla consulta el pedido cada 3 s. Uno vigente por modelo
  y packing (índice único): un doble clic o dos personas devuelven el mismo pedido.
- Estados: ENVIANDO, CREADA (con su número), FALLIDA (no se creó nada; se puede corregir y volver a pedir) e
  INCIERTA (error inesperado, o ENVIANDO de más de 10 min por un reinicio a mitad). Una INCIERTA **nunca** se
  reintenta: hay que mirar en Garantías; GTG no pide otra para ese modelo.
- El botón solo aparece si el servidor ya tiene la función y la clave (`GET /mi-usuario` con `activo`): el
  frontend se publica al fusionar y el backend recién al reiniciar.
- Para activarlo: generar la clave una vez (comando en `.env.example`), ponerla en `GARANTIAS_CLAVE_CIFRADO` del
  `.env`, desplegar y reiniciar el backend. Vacía = apagado. Si se cambia la clave, todos vuelven a guardar su usuario.

## Control y menciones (2026-12-04)

- **Pantalla «OT en Garantías»** (`/ot-garantias`, `OTGarantiasPage`): todas las OT pedidas desde GTG (las últimas 300),
  con quién la pidió (usuario de GTG y de Garantías), cuándo, packing, modelo, código, número y a quién avisó. Filtro
  «Mías y donde me mencionaron» y buscador. **Solo lectura** (`ot_packing_service.listar`, `GET /api/ot-packing/pedidos`):
  la ven todos los que ven los packings (router `control` con `require_ver_packing`), para que un mencionado de
  GARANTIAS o IMPORTACIONES pueda abrirla.
- **Mencionar al crear:** en el formulario, «Mencionar a» con botones @USUARIO (hasta 10). Se puede mencionar a usuarios
  activos de ADMINISTRADOR, CONTROL_CALIDAD, GARANTIAS e IMPORTACIONES (`ROLES_MENCIONABLES`; MARKETING no recibe
  avisos). Un nombre que no vale se **rechaza**, no se ignora. Se guardan en `ot_packing.mencionados_json`.
- **Aviso:** `_avisar_mencionados` corre al terminar `ejecutar`: campana (`OT_GARANTIAS`, referencia `ot:<id>`) y celular,
  solo si la OT quedó **CREADA** («MLUIS creó la OT3121 y te mencionó · Packing 2026-86 · M00001») o **INCIERTA**. Una
  FALLIDA no creó nada y no avisa. Mejor esfuerzo: un aviso caído no cambia la OT. El push va con `categoria=None`
  (como una mención de WhatsApp: no se apaga desde «Mis avisos»).

## Estado leído de Garantías (2026-12-04)

Pedido de Jhordy; vista previa aprobada: artefacto «Estado de la OT leído de Garantías» (4 vistas).

| En Garantías | Qué significa | ¿Otra OT? | Aviso |
|---|---|---|---|
| Abierto | Recién mandada desde GTG (así la crea GTG) | No | Ninguno |
| Proceso | Se le está haciendo seguimiento | No | Ninguno |
| Terminado | Ya se envió el correo e informó al área | No | Importaciones (todos los activos), quien la pidió y los mencionados; una sola vez |
| Cerrado | Final, como Terminado (supuesto, a confirmar) | No | Ninguno |
| Anulado | En GTG queda ANULADA | **Sí** | Quien la pidió y los mencionados |

- **Cómo se lee:** `ot_packing_service.leer_estados` usa `garantias_service.consultar` (usuario lector del `.env`,
  página de detalle `OrdenTrabajoV.php`, nunca los listados). Solo las OT CREADA con número que no están Cerradas ni
  Anuladas. Hilo propio cada `OT_ESTADO_CADA_MIN` (10; 0 = apagado; la primera al minuto de arrancar) y «Leer ahora»
  (`GET /api/ot-packing/pedidos?leer=1`, en segundo plano, como mucho cada 20 s). Garantías caído: se detiene, queda lo
  último leído con su hora y no avisa. Un número que no existe o un estado que no es de los cinco: se deja como estaba.
- **Dónde se guarda:** `ot_packing.estado_garantias` / `estado_leido_at` y cada cambio en `ot_packing_estados` (con
  cuándo lo vio GTG, no cuándo pasó allá). El UPDATE va condicionado al estado anterior: cada cambio se anota y avisa
  una sola vez. Al crearse la OT queda Abierto.
- **Anulada:** no es otro valor de `estado` (su CHECK no se toca): `_pedido_dict` muestra ANULADA cuando una CREADA
  tiene `estado_garantias = 'Anulado'`. El índice único pasó a `ux_ot_packing_vigente2`, que deja fuera FALLIDA y
  anuladas. Anulado y Cerrado ya no se vuelven a leer.
- **OT de antes de esta función** (sin estado guardado): la primera lectura anota el estado **sin avisar** (sería
  noticia vieja).
- **Pantalla:** el control tiene pestañas por estado (en el celular se deslizan de costado), barra de pasos con la
  fecha de cada uno, «Leer ahora» y la hora de la última lectura. La hoja del modelo muestra la OT vigente con su
  estado y, si quedó anulada, «Crear otra OT en Garantías». Movimiento con `utils/movimiento.ts` (también con las
  animaciones de Windows apagadas): cascada al cambiar de pestaña, cada tramo crece, y una OT que cambia de estado
  destella y su insignia rebota.

## Siguiente

1. ~~Seguimiento de OT con el estado leído de las páginas de detalle~~: hecho el 2026-12-04 (arriba).
2. Resolver una INCIERTA desde GTG («ya la revisé en Garantías»), con motivo.
3. ~~Decidir si se quita «Abrir caso»~~: **casos quitados el 2026-12-01** (rama `claude/quitar-casos`). **El chat interno
   del equipo se conserva** (pedido de Jhordy, 2026-12-01):
   la OT reemplaza al seguimiento del caso, no a la conversación del equipo.
