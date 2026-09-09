# Guía de usuario — BD_MEJORADA

Esta guía explica cómo usar la aplicación web de BD_MEJORADA. Está escrita para el administrador que consulta y prepara cambios sobre la información técnica de productos.

**Importante:** durante esta etapa, la aplicación **nunca modifica** el archivo Excel original. Todo lo que hagas (editar, agregar, ejecutar dry-run) es una simulación segura sobre una copia de prueba. Verás el aviso "MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO" en la parte superior de cada pantalla como recordatorio.

Si todavía no tienes la aplicación levantada, o necesitas crear/gestionar tu usuario administrador, ver `docs/LOCAL_RUN_GUIDE.md` y `docs/ADMIN_MANAGEMENT.md` (Etapa 7) antes de continuar con esta guía.

## Iniciar sesión

1. Abre la aplicación en tu navegador (la dirección te la da quien administra el servidor).
2. Ingresa tu usuario y contraseña.
3. Si te equivocas varias veces seguidas, la cuenta se bloquea temporalmente por unos minutos como medida de seguridad -- el mensaje te indica cuánto falta.
4. Puedes mostrar u ocultar la contraseña con el botón "Mostrar"/"Ocultar" junto al campo.

## El Dashboard

Es la primera pantalla que ves al iniciar sesión. Muestra:

- Totales generales (productos, completos, incompletos, % de completitud).
- FT.WEB y VIGENTE actuales.
- Productos con errores de especificaciones técnicas.
- Qué falta por sección (Aplicación, Recomendaciones, Accesorios, Medidas, Peso, Empaque).
- Rankings por Marca, Familia y Línea de negocio.

La mayoría de las tarjetas son clicables: te llevan directamente al listado de productos ya filtrado (por ejemplo, "Con errores Campo/Valor" te muestra solo esos productos).

## Buscar productos

En "Buscar productos" tienes dos formas de buscar:

- **Búsqueda individual:** escribe un Modelo o un SKU y presiona Buscar.
- **Búsqueda masiva:** copia una columna de Modelos o SKU desde Excel y pégala en el cuadro de texto (una entrada por línea). Presiona Filtrar. Verás cuántos se encontraron, cuántos no, y si hay duplicados o resultados ambiguos.

## Crear producto desde ZK (2026-08-29)

Si buscas un Modelo o SKU y no aparece en BD_PRODUCTOS, la aplicación
consulta automáticamente ZK_ORDENAMIENTO.xlsx. Si lo encuentra, con una única
coincidencia, verás un aviso "Se encontró en ZK_ORDENAMIENTO.xlsx" con el
botón **Crear desde ZK**.

- Si el Modelo o el SKU son ambiguos en ZK (aparecen más de una vez), o si el
  Modelo y el SKU indicados apuntan a productos distintos, la aplicación
  **no** ofrece crear: bloquea y explica por qué. Resuélvelo revisando
  ZK_ORDENAMIENTO.xlsx directamente -- la aplicación nunca elige por ti entre
  varias coincidencias.
- Al pulsar "Crear desde ZK" se abre un borrador con la etiqueta "Nuevo desde
  ZK", precargado con Modelo, SKU, Descripción, Marca, Familia/Subfamilia
  (con sus códigos), L. Negocio y Orden. Verás claramente qué se precargó y
  qué falta completar.
- Nº ORDEN, AVANCE, VIGENTE y FT. WEB **nunca** vienen de ZK: los calcula la
  aplicación, igual que en cualquier alta.
- Completa Aplicación, Recomendaciones, Observaciones y las especificaciones
  técnicas que falten, en la misma grilla o en "Editar en ficha".
- "Generar auditoría previa" vuelve a comprobar que el producto no se creó
  mientras tanto y que la identidad sigue siendo válida en ZK, antes de
  mostrar la auditoría. Si alguien ya lo creó, te lo dice y te ofrece ir a
  editarlo en vez de crear un duplicado.
- El dry-run y el guardado real son los mismos de cualquier alta: nunca se
  registra nada en el Excel productivo solo por abrir el borrador.

Búsqueda masiva: las entradas no encontradas en BD_PRODUCTOS que sí existen
en ZK se marcan "Solo en ZK", con su propio enlace "Crear desde ZK".

## Editar en grilla (varios productos a la vez)

Si necesitas editar varios productos al mismo tiempo, usa "Editar en grilla" en vez del editor de un solo producto: pega una lista de Modelos o SKU, presiona Filtrar, y edita los productos encontrados en una grilla tipo Excel (con navegación de teclado, copiar/pegar de rangos, deshacer, selector de columnas y filtros). Ver `docs/EXCEL_GRID_USER_GUIDE.md` para el manual completo. Esta vista no está disponible en celular -- en pantallas angostas usa el editor de un producto descrito abajo.

## Editar productos

1. Ve a "Editar productos" (o entra desde una búsqueda con "Ver / editar").
2. Verás el detalle del producto organizado en secciones plegables: Identificación y clasificación, Textos, Especificaciones técnicas, Características web, y Estado calculado.
3. Modifica los campos que necesites. Si dejas un campo vacío, se borrará ese valor cuando se guarde de verdad (no se conserva el anterior).
4. Los campos modificados se resaltan; puedes restaurar uno solo con "Restaurar" o descartar todos los cambios con "Descartar cambios".
5. Presiona "Generar auditoría previa" para ver exactamente qué cambiaría, sin guardar nada todavía.

### Especificaciones técnicas (31 parejas Campo/Valor)

Cada especificación es una pareja: un Campo (por ejemplo "Material") y su Valor (por ejemplo "Acero"). Reglas:

- Si llenas el Campo, también debes llenar el Valor (y viceversa) -- si no, es un error que bloquea el guardado.
- Puedes dejar ambos vacíos sin problema.
- El orden de las parejas nunca se reordena automáticamente.

## Agregar productos

1. Ve a "Agregar productos".
2. Copia una tabla completa desde Excel (con los encabezados en la primera fila) y pégala.
3. Puedes usar "Analizar encabezados" primero para ver qué columnas reconoció la aplicación, cuáles no reconoce, y si falta alguna columna imprescindible (Modelo, SKU) -- esto también habilita una sección "Corregir en grilla" debajo, donde puedes ajustar los datos celda por celda antes de generar la auditoría (ver `docs/EXCEL_GRID_USER_GUIDE.md`).
4. No hace falta que pegues Nº ORDEN, AVANCE, VIGENTE ni FT. WEB -- la aplicación los calcula automáticamente. Si los pegas, se ignoran.
5. Presiona "Generar auditoría previa".

**Importante sobre productos nuevos:** si un Modelo todavía no existe en el sistema de ordenamiento (ZK), la aplicación no puede saber si está VIGENTE o DESCONTINUADO, así que el alta de ese producto queda **bloqueada**. Esto es intencional: BD_MEJORADA no crea registros ahí, solo los consulta. Debes esperar a que el Modelo se registre en ese sistema antes de poder agregarlo aquí.

## Modo híbrido

Úsalo cuando tienes una tabla que mezcla productos que ya existen con productos nuevos. Cada fila se clasifica automáticamente:

- **Existente:** el Modelo y el SKU ya coinciden con un producto real.
- **Nuevo:** ni el Modelo ni el SKU existen todavía.
- **Conflictivo:** el Modelo y el SKU pertenecen a productos distintos ya existentes -- esto siempre bloquea, nunca se sobrescribe algo por error.
- **Duplicado en la carga:** el mismo Modelo o SKU aparece dos veces en la tabla que pegaste.
- **Inválido:** falta algún dato obligatorio.
- **Sin cambios:** existe y es idéntico a lo que ya hay guardado.

Puedes filtrar el detalle por categoría para revisar solo un tipo a la vez. Igual que en Agregar productos, tras pegar la tabla puedes usar la sección "Corregir en grilla" para ajustar datos antes de generar la auditoría -- la columna "Estado" muestra la clasificación de cada fila y no se puede editar manualmente (la calcula siempre el servidor).

## Vista previa de ficha técnica

Desde Editar, Editar en grilla, Agregar, Modo híbrido y Auditoría previa puedes abrir una vista previa que reproduce visualmente la ficha técnica comercial del producto (actual o con tus ediciones en memoria), sin guardar nada. Desde la fase 2026-08-29 puedes además **editar directamente sobre la ficha** ("Editar en ficha") en vez de solo mirarla. Ver `docs/TECHNICAL_SHEET_PREVIEW_USER_GUIDE.md` para la guía completa.

Esa misma sección del editor incluye "Imagen del producto": analiza el fondo de la fotografía del SKU y, si hay un método confiable, genera una variante con fondo transparente que puedes comparar y aprobar antes de que se use en la ficha. Ver `docs/PRODUCT_IMAGE_BACKGROUND_PROCESSING.md`.

Cualquier listado de productos (búsqueda masiva, resultados filtrados) ofrece "Exportar seleccionados/todos" y "Editar resultados en grilla" -- este último abre la grilla tipo Excel directamente con esos resultados, sin repetir la búsqueda. Ver `docs/GRID_EXPORT_ACTIONS.md`.

## Auditoría previa

Es el resumen que se genera antes de cualquier guardado (real o de prueba). Muestra cuántos productos son nuevos/existentes/con errores, cuántas celdas cambiarían, y cómo quedarían AVANCE, VIGENTE y FT. WEB después del cambio. Si hay errores bloqueantes, no podrás continuar hasta resolverlos.

## Dry-run (prueba de guardado)

Después de generar una auditoría previa sin errores bloqueantes, puedes ejecutar un "dry-run": es una prueba completa del proceso de guardado (respaldo, copia temporal, verificación) que se ejecuta **sobre una copia aislada en el servidor**, nunca sobre el Excel real. Al terminar verás:

- **PRUEBA COMPLETADA** (o un mensaje de error si algo falló).
- **Original modificado: NO** -- confirma que el archivo real no se tocó.
- Si el respaldo y la copia temporal se crearon y verificaron correctamente.

El botón "GUARDAR EN EXCEL — PRÓXIMAMENTE" aparece siempre deshabilitado en esta etapa -- la escritura real sobre el archivo todavía no está habilitada.

## Historial

Consulta todas las operaciones realizadas (incluidos los dry-run), quién las hizo, cuándo, y qué habría cambiado. Puedes filtrar por Modelo, SKU, usuario o estado. Al abrir el detalle de una operación ves la línea de tiempo completa y, si aplica, los cambios celda por celda.

## Entender los errores

- **Errores Campo/Valor:** una especificación técnica incompleta (ver arriba). Bloquean el guardado.
- **VIGENTE no determinado:** el Modelo no está en el sistema de ordenamiento ZK. Bloquea el alta o la edición de ese producto.
- **Conflicto de identificación:** el Modelo y el SKU no corresponden al mismo producto. Bloquea.
- Las advertencias (huecos en las especificaciones, códigos de familia faltantes) no bloquean, pero te avisan por si quieres revisarlos.

## Cerrar sesión

Usa el botón "Cerrar sesión" en la esquina superior derecha, disponible en cualquier pantalla. Esto invalida tu sesión también del lado del servidor -- si vuelves a abrir la aplicación, tendrás que iniciar sesión de nuevo.

## Instalar BD_MEJORADA como aplicación (2026-08-05)

Cuando el navegador lo permite (Chrome/Edge de escritorio o Android), aparece un botón **Instalar** junto a tu usuario en la esquina superior derecha. Al hacer clic se abre el diálogo de instalación propio del navegador; una vez instalada, la aplicación se abre en su propia ventana, sin barra de direcciones. En iPhone, usa Compartir → "Agregar a pantalla de inicio" desde Safari (Apple no ofrece instalación automática). Ver `docs/PWA_INSTALLATION_GUIDE.md` para el detalle completo.

## Cuando el servidor no está disponible

Si la aplicación no puede conectar con el servidor (apagado, sin red), verás una pantalla dedicada -- nunca un dashboard con datos viejos ni una pantalla en blanco -- con un mensaje claro, la hora del último intento, y un botón **Reintentar**. La aplicación distingue "sin conexión a Internet" de "el servidor no responde".

## Actualizaciones de la aplicación

Cuando hay una versión nueva de GTG.BIDATA, verás un aviso en la parte inferior: "Hay una nueva versión disponible". Si tienes cambios de edición sin enviar a auditoría previa, la aplicación te lo advierte antes de actualizar (actualizar recarga la página y los perdería) -- puedes cancelar, terminar tu edición, y actualizar después con "Más tarde".

## Acceso remoto de prueba (Tailscale Funnel)

Cuando el administrador activa una prueba remota, la aplicación es accesible
desde una URL HTTPS pública (`https://<dispositivo>.<tailnet>.ts.net`) además
de `http://127.0.0.1:8000` en la propia PC. El inicio de sesión sigue siendo
el mismo (usuario/contraseña de administrador) y la escritura real sigue
deshabilitada. Esta publicación es temporal -- se apaga al terminar la
prueba, no queda disponible de forma permanente. Ver
`docs/REMOTE_TEST_CHECKLIST.md` para la guía de prueba desde celular.

## Novedades de la fase UX 2026-08-06

- **Dashboard más rápido:** una sola carga consolidada en vez de varias peticiones separadas, con hora de "Última actualización" y botón "Reintentar" si algo falla.
- **Búsqueda masiva ya no se pierde:** al abrir un producto encontrado y volver (botón "Volver a resultados" o gesto Atrás del navegador), la lista, el texto pegado y la selección siguen ahí. El editor de un producto muestra "Producto N de M" con Anterior/Siguiente cuando se abrió desde una búsqueda, conservando los cambios de cada producto visitado; "Auditar todos los cambios acumulados" genera una sola auditoría previa conjunta.
- **La ficha propuesta ahora señala el error exacto:** la fila de la pareja Campo/Valor incompleta se marca dentro de la propia ficha (apagable con "Mostrar revisión en la ficha"), con un botón "Ir al campo" que lleva directo al campo del formulario o celda de la grilla.
- **Diseño más moderno:** login y menú de navegación con un fondo translúcido sutil (glassmorphism), sin afectar la grilla de edición ni la ficha técnica.

Ver `docs/DASHBOARD_REMOTE_OPTIMIZATION.md`, `docs/SEARCH_EDIT_WORKSPACE.md`, `docs/TECHNICAL_SHEET_ERROR_REVIEW.md` y `docs/GTG_BIDATA_VISUAL_SYSTEM.md` para el detalle técnico.

## Actualizar DATA (2026-08-07)

Nueva entrada **Actualizar DATA** en el menú. Automatiza lo que antes se hacía a mano:
pegar los Modelos en `ZK_ORDENAMIENTO.xlsx!CONSULTA` y copiar de vuelta los datos.

### Cómo se usa

1. **Analizar cambios.** Compara los 7.571 productos contra ZK. Tarda unos segundos.
   **Analizar no modifica ningún archivo**: solo lee.
2. **Revisa el resumen.** Cuántos coinciden, cuántos tienen cambios, cuántos están solo
   en un lado, duplicados, conflictos y datos incompletos.
3. **Mira la comparación antes/después.** Cada fila muestra el valor actual, el que
   propone ZK, y de qué hoja y fila de ZK viene. Puedes filtrar por sección, por campo o
   buscar por Modelo/SKU/descripción.
4. **Selecciona lo que quieras aplicar**, celda por celda o con «Seleccionar todos los
   válidos». Lo que no selecciones no se toca.
5. **Genera la auditoría previa.** Muestra exactamente qué se va a escribir.
6. **Dry-run** para ensayar sin riesgo, y **Guardar de verdad** para aplicarlo.

### Cosas que conviene saber

- **Solo se pueden actualizar nueve campos**: SKU, Descripción Corta, Marca, CODIGO
  FAMILIA, FAMILIA, CODIGO SUB-FAMILIA, SUB-FAMILIA, L.NEGOCIO y ORDEN. El Modelo, el
  Nº ORDEN y las especificaciones técnicas nunca se tocan desde aquí.
- **ZK no siempre tiene razón.** Algunas descripciones de ZK son peores que las actuales
  (pierden voltaje, color o potencia; una tiene un error de tipeo evidente). Por eso hay
  que revisar y seleccionar, no aplicar todo a ciegas.
- **La mayoría de los cambios son de formato**, no de contenido: ZK guarda los códigos
  con ceros a la izquierda (`0187`) y BD_PRODUCTOS los tenía como número (`187`). Se
  decidió que ZK manda en el formato, así que aparecen como cambios.
- **Si ZK no tiene un dato, no se borra el que ya existe.** Se muestra como «datos de ZK
  incompletos» y esa celda no se puede seleccionar.
- **Un producto que está en ZK y no en BD_PRODUCTOS no se agrega solo.** Se cuenta y se
  lista, pero para darlo de alta hay que usar «Agregar productos».
- Puedes **exportar la auditoría a CSV** desde cualquier sección.
- En el **celular** verás tarjetas por producto en vez de la tabla ancha.

### Guardar de verdad

El botón pide dos confirmaciones a propósito: marcar una casilla y escribir `GUARDAR`.
Antes de escribir se crea un respaldo verificado, y si la comprobación posterior falla la
operación se revierte sola. Aun así, **el cambio es real**: revisa la auditoría antes.

---

## Cuando un guardado no se puede completar (desde 2026-08-24)

### "El archivo está abierto"

Si alguien tiene el libro abierto en Microsoft Excel, GTG.BIDATA **no guarda y
no modifica nada**: no crea respaldo, no crea archivo temporal, y tu auditoría
sigue vigente. Cierra Excel en todas las computadoras y pulsa **Comprobar
nuevamente**. Puedes pulsarlo las veces que quieras: no crea operaciones ni
gasta la auditoría.

### "Hay una operación pendiente de revisión"

Aparece un aviso en todas las pantallas y los guardados nuevos quedan
bloqueados. Todo lo demás sigue funcionando: dashboard, búsqueda, lectura e
historial.

Entra por **Conciliación** en el menú (o pulsa *Revisar operación* en el
aviso). Un asistente de cinco pasos te muestra qué decía cada celda antes, qué
debía decir y qué dice hoy en el archivo real, y concluye con un veredicto en
lenguaje claro.

Guía paso a paso, con los cinco veredictos posibles:
`docs/RECONCILIATION_USER_GUIDE.md`.

### Lo que la aplicación nunca hará

Forzar un desbloqueo, ignorar un estado incierto, cerrar Excel por ti,
restaurar sin verificar ni marcar una operación como completada sin evidencia.
Cuando no puede demostrar qué pasó, lo dice y se mantiene bloqueada.

## Migración de columnas calculadas (desde 2026-08-24)

**Menú → 🧮 Migración CJ/CK/CL** (`/administracion/migracion-columnas-calculadas`).

Las columnas **AVANCE**, **VIGENTE** y **FT. WEB** del Excel todavía tienen
fórmulas viejas en la mayoría de los productos. Esta pantalla las convierte en
valores calculados por GTG.BIDATA, que es lo que la aplicación ya escribe cada
vez que guardas un producto.

**Esta pantalla no modifica el archivo real.** Genera una **copia** para que la
revises en Excel antes de decidir nada. No hay ningún botón que aplique la
migración sobre producción.

### 1. Ejecutar auditoría

Pulsa **📋 Ejecutar auditoría**. Tarda unos 15 segundos: lee los 7.622
productos y calcula qué debería decir cada una de las tres columnas. **No
escribe nada.**

Al terminar verás:

- cuántos productos **cambiarán** y cuántos ya **coinciden**;
- cuántos quedaron **bloqueados** (si hay alguno, no se puede generar la copia);
- cuántas fórmulas se van a eliminar;
- **por qué cambia cada celda**, que es lo importante:
  - *misma sustancia, redacción normalizada* — dice lo mismo con otras
    palabras (`"Falta medidas, "` → `"Faltan medidas."`);
  - *la regla mejorada detecta un pendiente que la fórmula no veía* — la
    fórmula solo miraba la primera pareja Campo/Valor;
  - *el valor guardado quedó atrás respecto de la fuente* — VIGENTE mostraba un
    dato viejo comparado con `ZK_ORDENAMIENTO.xlsx`;
  - *cambia porque cambió el AVANCE* — FT. WEB sigue a AVANCE.

Una diferencia **no es un error**. La mayoría son la regla mejorada haciendo su
trabajo.

### 2. Revisar productos

Los filtros muestran solo lo que te interesa: **Cambiarán**, **Coinciden**,
**Bloqueados**, **No están en ZK**, **Errores Campo/Valor**, **Ya migrados**,
**Con advertencias**. También puedes buscar por Modelo, SKU o número de fila.

En cada producto, **Ver detalle** muestra las tres columnas con su valor
**actual** y su valor **propuesto**. Un AVANCE vacío aparece como
*(vacío — sin pendientes)*: significa que el producto está completo, no que
falte calcularlo.

### 3. Generar la copia

Si no hay bloqueados, pulsa **📄 Generar copia para validar**. Tarda alrededor
de un minuto. Puedes cerrar la pantalla o perder la conexión: el servidor
termina igual y al volver a entrar verás en qué quedó.

Al terminar aparece **«Copia lista para validación manual»** con el nombre del
archivo y los pasos para revisarlo en Excel. Ábrelo, comprueba que Excel no
pide reparar nada y que al hacer clic en una celda de AVANCE, VIGENTE o FT. WEB
la barra de fórmulas **no empieza con `=`**. Cierra sin guardar.

Después avisa el resultado. Aplicar la migración sobre el archivo real es una
autorización aparte, y todavía no está disponible.

### Si aparece un aviso de bloqueo

Si hay una conciliación pendiente o un mantenimiento en curso, la pantalla lo
dice y **no deja generar la copia** — pero sí deja auditar, porque revisar el
estado durante un problema es justamente lo útil.
