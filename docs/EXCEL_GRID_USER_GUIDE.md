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
- **Shift + clic** o **arrastrar el mouse**: selecciona un rango rectangular (se resalta en azul).
- **Flechas**: mueven la celda enfocada.
- **Shift + flechas**: extienden la selección de rango.
- **Tab / Shift+Tab**: mueven el foco a la celda siguiente/anterior.
- **Home / End**: van al principio/final de la fila (útil para llegar a las columnas calculadas, que están al final).

## 3. Editar

- Empieza a escribir directamente sobre una celda enfocada (reemplaza el contenido), o presiona **Enter** o doble clic para editar sin borrar lo que ya había.
- **Enter** confirma el cambio y baja a la fila siguiente. **Escape** cancela la edición sin aplicar nada.
- Los valores nunca se convierten a número: ceros iniciales, guiones y acentos se conservan tal cual los escribas.
- **Modelo y SKU no pueden quedar vacíos** -- si lo intentas, aparece un aviso y la edición se rechaza (el valor anterior se conserva). Esto es una ayuda del navegador; el bloqueo real y definitivo lo aplica el servidor al generar la auditoría previa.

## 4. Copiar y pegar

- **Ctrl+C** copia la celda o el rango seleccionado en formato de texto (compatible con pegar directamente en Excel).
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
