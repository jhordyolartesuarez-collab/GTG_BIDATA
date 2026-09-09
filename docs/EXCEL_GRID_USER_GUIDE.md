# Guía de usuario — Grilla tipo Excel (ProductExcelGrid)

Esta guía explica la experiencia de edición tipo Excel Nivel 2 agregada en esta fase (2026-08-05), disponible en **Editar en grilla** (`/productos-grilla`), y como vista secundaria dentro de **Agregar productos** y **Modo híbrido** después de analizar una tabla pegada. Complementa `docs/USER_GUIDE.md` (que sigue vigente para el editor de un solo producto, la búsqueda y el resto de la aplicación).

**Recordatorio vigente:** la escritura real sobre el Excel sigue deshabilitada. Todo lo que hagas en la grilla (editar, pegar, borrar, deshacer) vive solo en memoria del navegador durante la sesión; solo se "prueba" un guardado real mediante dry-run, nunca se guarda de verdad.

## 1. Cuándo usar la grilla vs. el editor de un producto

| Situación | Herramienta |
|---|---|
| Editar un solo producto con calma, revisando cada sección | Editar productos → Ver/editar (`/productos/:modelo`) |
| Editar varios productos a la vez, pegando una lista de Modelos/SKU | Editar en grilla (`/productos-grilla`) |
| Dar de alta productos nuevos pegando una tabla completa desde Excel | Agregar productos, luego "Corregir en grilla" |
| Cargar un lote mixto (existentes + nuevos + posibles conflictos) | Modo híbrido, luego "Corregir en grilla" |
| Usar el celular | Editor de un producto (la grilla no se muestra en pantallas angostas, ver sección 8) |

## 2. Seleccionar celdas

- **Clic**: selecciona/enfoca una celda.
- **Clic en el encabezado**: selecciona esa columna entera (dentro de las filas que el filtro deja a la vista).
- **Ctrl+A**: selecciona todas las filas y columnas a la vista. Púlsalo **otra vez** y te dice cuántas filas oculta el filtro y cuántas columnas están ocultas -- no las selecciona en silencio, porque no debes poder borrar lo que no ves.
- **Escape**: cancela la selección (si estás editando una celda, Escape cancela la edición, como siempre).
- Debajo de la barra ves siempre el tamaño: «Selección: 12 fila(s) × 3 columna(s) (36 celda(s))».
- **Shift + clic** o **arrastrar el mouse**: selecciona un rango rectangular (se resalta en azul).
- **Flechas**: mueven la celda enfocada.
- **Shift + flechas**: extienden la selección de rango.
- **Tab / Shift+Tab**: mueven el foco a la celda siguiente/anterior.
- **Home / End**: van al principio/final de la fila (útil para llegar a las columnas calculadas, que están al final).
- **F2**, **Ctrl+Home**, **Ctrl+End**, **Re Pág** y **Av Pág** funcionan como en Excel. Son navegación nativa de AG Grid: no se reimplementaron.

## 3. Editar

- Empieza a escribir directamente sobre una celda enfocada (reemplaza el contenido), o presiona **Enter** o doble clic para editar sin borrar lo que ya había.
- **Enter** confirma el cambio y baja a la fila siguiente. **Escape** cancela la edición sin aplicar nada.
- Los valores nunca se convierten a número: ceros iniciales, guiones y acentos se conservan tal cual los escribas.
- **Modelo y SKU no pueden quedar vacíos** -- si lo intentas, aparece un aviso y la edición se rechaza (el valor anterior se conserva). Esto es una ayuda del navegador; el bloqueo real y definitivo lo aplica el servidor al generar la auditoría previa.

## 4. Copiar y pegar

- **Ctrl+C** copia la celda o el rango seleccionado en formato de texto (compatible con pegar directamente en Excel).
- **Aplicar valor a selección** (botón de la barra): copia el valor de la celda superior izquierda del rango al resto de la selección, como **una sola** operación de deshacer. No es una fórmula ni un relleno de series: es «pon este valor en estas celdas». Se salta las columnas calculadas, y se salta Modelo/SKU si el valor está vacío (te dice cuáles).
- **Ctrl+V**, con una celda de destino seleccionada, pega un rango completo copiado desde Excel (filas y columnas separadas por tabulaciones/saltos de línea). El pegado nunca interpreta `=`, `+`, `-` ni `@` como fórmula -- siempre se guarda como texto literal.
- Las columnas calculadas (Nº ORDEN, AVANCE, VIGENTE, FT. WEB) **ignoran lo que llegue pegado** sobre ellas -- la aplicación siempre las recalcula.
- Si el rango pegado excede el tamaño de la grilla (más filas o columnas de las que hay), el excedente se descarta y no genera error.
- Pegados grandes (más de 500 celdas) piden confirmación antes de aplicarse.

## 5. Borrar

- **Supr** o **Backspace** sobre una celda (o un rango seleccionado) la marca como **BORRADA** (fondo rojo, tachado) -- no borra la fila completa.
- Modelo y SKU no se pueden borrar así: aparece un aviso y esas celdas del rango se saltan.
- Las columnas calculadas tampoco se pueden borrar (son de solo lectura).

## 6. Deshacer, rehacer y restaurar

- **↶ Deshacer** (o Ctrl+Z) revierte la última operación local -- una edición de celda, un pegado completo (como una sola operación) o un borrado.
- **↷ Rehacer** (o Ctrl+Y / Ctrl+Shift+Z) vuelve a aplicar lo deshecho.
- **Restaurar celda** devuelve la celda enfocada a su valor original. Ojo: Enter confirma y baja a la fila siguiente, así que si acabas de editar, vuelve a hacer clic en la celda antes de restaurarla -- el botón actúa sobre donde está el cursor.
- **Restaurar fila** devuelve todas las celdas modificadas de esa fila.
- **Descartar todos los cambios** limpia toda la sesión de edición local, con una confirmación antes de aplicarse (no se puede deshacer después).
- Este historial es completamente local al navegador -- nunca se mezcla con el historial externo de operaciones guardadas (sucesor de LOG_GESTION).

## 7. Mostrar/ocultar columnas y filtros

- El botón **Columnas ▾** abre un panel para buscar una columna por nombre, mostrarla u ocultarla, fijarla a la izquierda (📌) o restablecer la vista a su estado por defecto. Esto es una preferencia **solo visual**, guardada en el navegador (`localStorage`) -- nunca cambia el orden real de las 90 columnas de BD_PRODUCTOS ni se envía al servidor.
- La barra de filtros permite acotar qué filas se ven (texto libre, Marca, Familia, L. Negocio, VIGENTE, AVANCE completo/incompleto, con errores, con cambios locales) -- los filtros **nunca** cambian qué filas se envían al generar la auditoría previa, solo qué se ve en pantalla.

## 8. Errores y auditoría

- Las 31 parejas Campo/Valor se resaltan en la propia grilla si detectan una especificación incompleta (borde rojo) o un hueco intermedio (borde ámbar) -- esto es una ayuda visual, la validación real ocurre al generar la auditoría previa.
- Después de generar la auditoría previa, los errores y advertencias que devuelve el servidor también se resaltan sobre la celda correspondiente cuando es posible identificarla.
- Desde el panel de auditoría, el botón **"Ver en grilla"** (o hacer clic sobre una fila de cambios) regresa a la grilla, desplaza hasta la fila y enfoca la celda exacta.

## 9. Celular y tablet

A menos de 768px de ancho, la grilla de 90 columnas **no se muestra** -- en su lugar aparece un mensaje indicando que se necesita una pantalla más ancha, con enlaces al editor de un solo producto y a la búsqueda. Esto es intencional: una grilla de 90 columnas no es una buena experiencia en una pantalla angosta, sin importar la tecnología usada. El resto de las páginas (edición de un producto, búsqueda, resúmenes) siguen funcionando igual que antes en celular.

## 10. Limitaciones conocidas (honestas, no ocultas)

- **AG Grid Community no incluye selección de rango/portapapeles nativos** (son funciones de pago, AG Grid Enterprise) -- el arrastre con mouse, Shift+flechas y Ctrl+C/Ctrl+V de rangos están implementados a mano en esta aplicación, sin depender de ninguna licencia comercial.
- El resaltado de "celda con error del servidor" solo puede ubicar automáticamente la celda exacta cuando el mensaje del backend sigue el formato documentado de Campo/Valor; otros errores/advertencias llevan a la fila correcta pero no siempre a la celda exacta.
- La grilla no reemplaza Excel: no hay fórmulas, ni hojas múltiples, ni gráficos -- por diseño (Nivel 2, no Nivel 3, ver `docs/EXCEL_LIKE_EDITING_PLAN.md`).

## Fase UX 2026-08-06

Sin cambios funcionales en la grilla. El botón "Ir al campo" del panel de errores de la ficha técnica (accesible desde "Ver ficha técnica") sigue enfocando la celda exacta de la grilla, igual que antes -- ver `docs/TECHNICAL_SHEET_ERROR_REVIEW.md`.


## Fase 2026-08-25 -- mecánicas avanzadas

Se añadieron Ctrl+A con alcance explícito, Escape, indicador de rango,
selección de columna por su encabezado, «Aplicar valor a selección» y los dos
botones de restaurar. Todo sigue siendo **AG Grid Community**: no se instaló
Enterprise ni se activó ningún trial.

El detalle de qué se implementó, qué ya era nativo y qué sigue sin existir
(relleno de series, selección no contigua, fórmulas) está en
`docs/EXCEL_GRID_ADVANCED_INTERACTIONS.md`.


## Fase 2026-08-29 -- abrir la grilla desde una búsqueda ya hecha

"Editar resultados en grilla" desde `/buscar` (búsqueda masiva) o desde
cualquier listado filtrado (`/productos`, incluidos los enlaces "Pendientes
por sección" del dashboard) abre esta misma grilla con `?origen=workspace` --
usa DIRECTAMENTE los resultados que ya tenías, sin volver a pegar ni a
filtrar. Un aviso arriba de la grilla lo indica ("Editando N resultado(s) de
tu búsqueda") con un enlace "← Volver a resultados". El límite es 500 --
igual que exportar; por encima, el botón que abre la grilla explica el motivo
en vez de abrir un recorte. Ver `docs/GRID_EXPORT_ACTIONS.md`.

La ficha técnica abierta desde esta grilla (o desde Agregar/Híbrido) ahora
también admite edición directa -- ver la sección "Editar en ficha" de
`docs/TECHNICAL_SHEET_PREVIEW_USER_GUIDE.md`. Escribe en el MISMO overlay de
la grilla: un cambio hecho desde la ficha aparece de inmediato en la grilla,
y viceversa.
