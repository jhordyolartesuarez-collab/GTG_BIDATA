# Operaciones: descargas de contenedores (2026-12-18)

Reemplaza a los Excel del área de operaciones, «CONTROL PACKING 2026 OPERACIONES» (tablero) y su hoja de registro.
Pedido de Jhordy: «control total para el usuario de operaciones» y calidad de datos. Rol `OPERACIONES` (y el
administrador). Relacionado: [[DESCARGA_CONTENEDORES]], [[OT_GARANTIAS]].

## Qué ve y qué hace

| Pantalla | Ruta | Para qué |
|---|---|---|
| Tablero | `/operaciones` | Año, mes, empresa y búsqueda. Primero, packings y contenedores descargados, cada uno en su cuadro (del periodo y de todo el año, con lo que falta confirmar y descargar). Cifras: toneladas, unidades y SKUs, cumplimiento, cajas por hora y por persona·hora, sobre estadía. Toneladas por mes (tocar un mes filtra), comparar packings por la medida que se elija, top de marcas descargadas (por peso, solo packings ya descargados). Dos tablas: «Packings» y «Descargas registradas» (todas las columnas del «Detalle por packing» de su Excel, con totales) |
| Agenda | `/operaciones/agenda` | Lo que falta descargar, ordenado por margen hasta el vencimiento de la sobre estadía; «Por confirmar»: lo de los últimos 30 días que ya se habría descargado, con su fecha editable y un botón. «Confirmar los N que Calidad ya fotografió» pone al día todo junto |
| Calidad de datos | `/operaciones/calidad` | Lo que no cuadra entre la hoja del año, GNRL y lo contado; cajas pesadas para planear personas y equipo |
| Registrar descarga | `/operaciones/P2026-108` | Lo de importaciones (se llena solo), el reloj (empezar, pausar, terminar), el formulario, las cajas pesadas y el contenido del packing de mayor a menor peso |

Además: Control Packing UL y Buscar productos en lectura, como IMPORTACIONES, y «Mis avisos» para activar los de su
celular (2026-12-19: antes la campana daba error). Desde el 2026-12-19 conversa en los chats de los packings
(`ROLES_CHAT_PACKING`, como todas las áreas, [[CHATS]]): escribe, lo mencionan con @ y recibe sus avisos. Sin almacén. El
administrador lo revisa con «Ver como OPERACIONES» (pantalla Usuarios, manual §11).

## De dónde sale cada dato

- **Importaciones (solo lectura):** `descarga_contenedores_service.libro`, la copia del Excel que importa el
  administrador. Hoja del año: empresa, proveedor, contenedores, llegada al Callao, vencimiento (F. VENC), descarga
  prevista, almacén, cajas y kilos. GNRL: líneas, unidades, cajas, kilos (cajas × peso por caja) y marca.
- **Operaciones (base auxiliar, tabla `descargas_operaciones`):** fecha programada (vacía = la de importaciones),
  fecha real, horas, pausas, personas, cuadrilla, cajas contadas y dañadas, precinto, equipo y observaciones. Nunca en
  un Excel.
- **Calidad (solo lectura, `operaciones_service._fechas_calidad`):** el día en que ya tenía fotos del producto
  (carpeta `ALLI`) de 1 de cada 10 modelos. Se busca en lo previsto desde hace 30 días.
- **Calculado (`operaciones_service._fila`, solo en el servidor):** estado (`PENDIENTE`, `EN_CURSO`, `DESCARGADO`,
  `SIN_REGISTRO` = ya pasó la fecha prevista o Calidad ya lo fotografió, y operaciones no lo registró), puntualidad
  frente a la fecha que programó operaciones (antes, a tiempo, fuera de fecha; el Excel llamaba «Recibido» tanto a lo puntual como a lo adelantado),
  sobre estadía (descarga después del vencimiento), horas efectivas (fin − inicio pasada la medianoche, menos pausas)
  y productividad (cajas contadas, o las de importaciones, entre horas y personas).

## Decisiones

- **Calidad corrige a importaciones (2026-12-19, caso P2026-125):** importaciones lo tenía para el 21/12 y Calidad lo
  fotografió el 16/12. No se fotografía lo que no se descargó, así que vale la fecha más temprana de las dos
  (`operaciones_service._estado`). Con los datos reales, 2026 solo difería en el 125. La carpeta del modelo no sirve de
  señal: se crea con solo abrirlo (el P2026-97 se abrió 26 días antes de llegar).
- **GTG reemplaza el Excel de JCORTEZ (2026-12-19, decisión de Jhordy):** sus 5 descargas de noviembre (108, 98, 100,
  101, 109) se cargaron con `operaciones_service.guardar`, firmadas «JCORTEZ (su Excel)». Comprobado con una copia de
  los datos reales: 280 SKUs, 79 nuevos, 71 063 unidades, 7 343 cajas, 112 257 kg y 627,6 cajas por hora, igual que él.
- **SKUs nuevos:** salen de la columna NEW de GNRL. El Excel suele llegar sin ese título (celda X4; pasó el 14/11 y el
  07/12): GTG la reconoce igual (`columna_new`, ver [[DESCARGA_CONTENEDORES]]). Si no hay ninguna, muestra «—», nunca 0.
- **Kilos imposibles:** si los de GNRL no entran en los contenedores (P2026-97: 253 t en uno), el packing usa los de la
  hoja del año y no cuenta en el top de marcas.
- **El Excel de contenedores lo sube Jhordy** (2026-12-19: no por correo ni por importaciones). El tablero dice de qué
  día es el archivo que lee GTG (`operaciones_service._fecha_excel`).
- **Nada se confirma solo:** GTG propone la fecha y operaciones la confirma o la corrige. Hasta hoy, el botón dice «Se
  descargó»; con una fecha futura, «Reprogramar», y el packing vuelve a «Por descargar».
- **Retirar una descarga (2026-12-19, JCORTEZ registró el P2026-129 sin querer):** «Retirar» en «Registradas hoy» de la
  Agenda y «Retirar descarga» en la ficha (`useRetirarDescarga`, `api.retirar`). Pregunta antes; es un `guardar` que solo
  manda la fecha programada, así que respeta el 409. Lo borrado no se guarda en otro lado.
- **Packings descargados (2026-12-19, prioridad de Jhordy):** cuenta lo que registró operaciones y lo de hace más de 30
  días sin registrar (`yaDescargado`: los meses de antes de usar GTG; la tarjeta dice cuántos son). Lo de los últimos 30
  días sin registrar no se cuenta: va aparte, «por confirmar» (`porConfirmar`, lo mismo que pide la Agenda).
- **Packings que faltan en el Excel (2026-12-19, pedido de Jhordy):** operaciones los agrega en la Agenda con número y
  fecha («+ Agregar packing», `api.agregar`); es un registro con solo la fecha programada. Cuando llega el Excel se junta
  por el número y se llena solo. «Quitar» solo sale en los agregados a mano: deja el registro vacío y
  `operaciones_service._ids` ya no lo cuenta. Los del Excel no se quitan, se reprograman.
- **Cambio de año (2026-12-19):** el tablero es de un año, pero la Agenda suma `otros`: lo de otros años que sigue por
  descargar o es de los últimos 30 días. Sin eso, el 1 de enero desaparecía lo pendiente de 2026.
- **Cumplimiento solo con fecha propia:** se mide frente a la que programó operaciones. La de importaciones se corrige
  después de descargar: al confirmar en bloque daría 100 % sin haber medido nada.
- **El reloj usa la hora del servidor** (`operaciones_service.reloj`): empezar pone la fecha y la hora de inicio,
  pausar y seguir suman minutos de pausa, terminar pone la hora de fin. Las horas se corrigen en el formulario.
- **Nada se pisa:** el formulario manda el `actualizado_at` que vio; si otra persona guardó antes, 409
  (`ConflictoError`), se recarga lo último y lo escrito sigue en pantalla. Lo escrito sin guardar se recuerda en el
  equipo (localStorage) aunque se recargue la página.
- **Calidad de datos solo señala** (`operaciones_service._alertas`); se corrige en el Excel de importaciones y se
  vuelve a importar. Errores: cajas o kilos que no cuadran entre la hoja del año y GNRL, más de 30 000 kg por
  contenedor, cajas con decimales, packing sin GNRL, cajas contadas distintas, fecha de descarga sin actualizar
  (posterior a la real o a las fotos de Calidad). Avisos: líneas sin cajas o sin peso
  (normal en repuestos), almacén escrito como número, fechas escritas como texto.
- **Cajas pesadas:** más de 25 kg por caja (referencia RM 375-2008-TR, `CAJA_PESADA_KG`). Solo se informa; no se
  inventa cuántas personas hacen falta.
- **Arreglo de lectura (2026-12-18):** la hoja «2026» trae filas de 2023 a 2025. `_leer_hoja_anio` las guardaba todas
  como P2026 («25-22» se leía como P2026-22 y mezclaba fechas y cajas). Ahora el año sale del número («26-108»). Esto
  también corrige las fechas de importaciones que muestra Control Packing UL en los packings de número bajo.

## Sin PC (2026-12-21)

Operaciones a veces trabaja de madrugada y la PC no puede quedar encendida toda la noche (Jhordy). Con la PC apagada,
`app.gtgbidata.org` abre el modo sin PC de siempre ([[PLAN_BUZON_SUPABASE]]) con una pestaña más, «Operaciones»: las
mismas pantallas (Agenda, Tablero, Calidad de datos y la ficha con el reloj), leyendo una copia y registrando en Supabase.

- **La copia:** mientras está encendida, la PC deja en `operaciones_copia` lo que muestran las pantallas
  (`operaciones_sin_pc.copiar`, en cada vuelta del buzón, solo si cambió algo). Con los datos reales: 22 filas, 261 KB;
  mirar si cambió toma 7 ms. Sin fotos, documentos ni chat. Solo el año en curso y lo pendiente de otros.
- **Quién entra:** `lectores_operaciones`, que escribe la PC con los mismos que deja pasar `deps.require_operaciones`.
  Cada persona tiene que haber entrado una vez con la PC encendida: ahí se crea su cuenta de Supabase.
- **Registrar:** cada guardado o toque del reloj es una fila del `buzon` (tipo `DESCARGA`): solo los campos que cambió y lo
  que veía en ellos. Vale la hora en que Supabase la recibió, no la del celular. Entre ellos se ven al momento.
- **Al encender:** la PC aplica en orden (`operaciones_service.aplicar_envio`), rehace la copia y borra las filas: Supabase
  queda vacío en cada vuelta. `buzon_aplicados` se escribe en la misma transacción que el cambio: si se corta antes de
  borrar, no se aplica dos veces.
- **Nada se pisa:** si alguien cambió en la PC ese mismo campo, no se guarda y avisa por la campana y al celular con lo que
  había escrito; campos distintos se juntan. Lo rechazado queda 30 días en Supabase con su motivo.
- **Lo que se calcula** (horas efectivas, productividad, puntualidad) sale cuando la PC enciende: no se reimplementa.
  `frontend/src/api/operacionesSinPc.casos.json` comprueba en los dos lados que lo visto sin PC es lo que después se guarda.
- **Arreglo de entrada:** con la PC apagada Cloudflare responde 530 (túnel caído), y la app solo reconocía 502 a 504:
  mostraba un error en vez del modo sin PC. Corregido en `AuthContext` (`sinBackend`) para todas las áreas.
- **La sesión sin PC** se renueva sola y sobrevive a recargar la página (sessionStorage); se pierde al cerrar la pestaña.
- **Si la PC se apaga con la app abierta**, hay que recargar la página para pasar al modo sin PC.
- **Solo Operaciones registra sin PC (2026-12-21, decisión de Jhordy):** Calidad no lo iba a usar. Se quitaron sus fotos y
  su revisión fuera de horario; con la PC apagada, los demás solo consultan productos. En el registro de la PC (desde el
  2026-12-17) no había ningún envío de Calidad. Las fotos que un celular no alcanzó a subir las retoma la app normal.
- **En el código:** la PC, `supabase_buzon.procesar_pendientes` (cada 20 s) y `operaciones_sin_pc.copiar`; el celular,
  `api/operacionesSinPc.ts` (`juntar` pone lo pendiente encima de la copia, `aplicarEnvio` lo aplica) y
  `OperacionesSinPc.tsx`. Las pantallas son las mismas: `usarSinPc` en `api/operaciones.ts` les cambia la fuente.
- **Activo desde el 2026-12-21 09:55** (PR #193): migración `0007_operaciones_sin_pc.sql` aplicada por Jhordy y
  `SUPABASE_OPERACIONES=true` en el `.env`, que reemplaza a `SUPABASE_BUZON`. Para apagarlo: `false` y reiniciar.
- **Probado en real:** con el sistema detenido y Windows encendido, Jhordy vio los datos cargar normal; sin cuenta, las
  tablas nuevas responden 401. **Falta ver** el primer registro real pasar a la PC y la PC apagada del todo: el guardado
  solo se probó con un Supabase simulado.
- **Cómo revisarlo:** en `logs/backend.log`, «Operaciones sin PC: N filas copiadas a Supabase» al arrancar y cuando cambia
  algo; «Buzon: solicitud N de X (P2026-…) -> APLICADO» por cada registro recogido.
- **Si alguien no puede entrar sin PC** («usuario o contraseña incorrectos»): que entre una vez con la PC encendida. DISEÑO
  no tiene cuenta: Supabase la rechazó el 2026-12-18, probablemente por la «ñ»; solo le impide consultar productos.

## Pendiente (preguntas a Jhordy)

- Qué datos escribe de verdad operaciones: los campos sin equivalente en su Excel (pausas, cuadrilla, cajas contadas y
  dañadas, precinto, equipo) son opcionales y se pueden quitar.
- Significado de las columnas K y B de la hoja del año, y si F. VENC es el vencimiento de la sobre estadía.
- Fotos del precinto y del contenedor, aviso diario de lo que vence: no están, a propósito.
- Descargar el tablero a Excel: no está; agregarlo si operaciones tiene que enviarlo.
