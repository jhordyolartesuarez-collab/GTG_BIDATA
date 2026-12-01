# OT en Garantías desde Control Packing

Objetivo (pedido de Jhordy, 2026-12-01): que una observación de un packing se convierta en una **Orden de Trabajo
real en Garantías** (el PHP de la LAN, `GARANTIAS_URL`), con el usuario de Garantías de quien la crea.
Reemplaza al "caso" de GTG: el único estado que cuenta es el de la OT en Garantías. Maquetas aprobadas:
artefacto «OT desde Control Packing» (5 vistas).

## Decisiones

- El formulario es el de Garantías. La persona solo llena **Codigo** (el SKU), **Cantidad** y **Problema**.
- Fijos: origen **Calidad** (3), estado **Abierto** (1), vendedor **Yban Cordova** (43) y técnico sin elegir.
- Cliente por el prefijo del packing: **SF** = RUC 20505172419 (SAFARI IMPORT S.A.C) e **IE** = RUC 20509622451
  (IMPORT EXPORT SAFARI S.A.C.). Razón social, dirección y contacto los trae Garantías.
  Contacto: el que el formulario deja elegido (el marcado `selected`, o si no hay, el primero de la lista).
  Decidido por Jhordy el 2026-12-01: también para IE, aunque exista el contacto «calidad».
- **Sin Documento**: con origen Calidad, Garantías desactiva ese campo (js/buscar-ticketOD.js). El packing va
  en el Problema («Packing SF-86: …») y en el Comentario Antes 1.
- Todas las fotos de la evidencia van en **un collage en Imagen Antes 1**, y los videos en VIDEOS (hasta 10).
- Cada persona guarda con **su propio usuario de Garantías**, porque Garantías toma el creador de la sesión. Su
  contraseña se guardará cifrada en GTG (opción 2 elegida). Pendiente de implementar.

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

## OT de prueba (pendiente, la corre Jhordy)

Se crea una sola, con su usuario, y después se anula en Garantías. Confirma cuatro cosas:
1. Que no quede media OT si algo falla. Hoy los pasos son en serie y sin reintento.
2. Que las comillas (`4 1/2"`) y las tildes lleguen bien.
3. Que no haya límite de tamaño para el collage (unos 640 KB con 6 fotos) ni para los videos del celular. Su
   formulario solo acepta png, jpg, jpeg, mp4 y wmv: un .webm podría rechazarse.
4. Que se vean los videos: Garantías no confirma la subida de videos.

## Siguiente (después de la prueba)

1. Usuario de Garantías por persona, cifrado («Mi usuario de Garantías»).
2. Endpoint y pantalla «Nueva Orden de Trabajo» desde la observación, con confirmación antes de enviar.
3. Seguimiento de OT con el estado leído de las páginas de detalle (nunca de los listados de Garantías).
