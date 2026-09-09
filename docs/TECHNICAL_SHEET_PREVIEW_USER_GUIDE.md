# Guía de usuario — Vista previa de ficha técnica

Explica cómo usar la vista previa de ficha técnica dentro de BD_MEJORADA. Complementa `docs/USER_GUIDE.md`. La vista previa reproduce visualmente la ficha técnica comercial (el mismo formato que hoy se genera como PDF para el catálogo), a partir de los datos que ya estás viendo o editando -- **no guarda nada, no genera PDF, no imprime**.

## Abrir la ficha

- **Editar un producto:** botón "Vista previa de ficha" junto a "Descartar cambios".
- **Editar en grilla:** selecciona una celda de la fila que quieres ver y presiona "Ver ficha técnica" en la barra de herramientas de la grilla.
- **Agregar productos / Modo híbrido:** igual que en la grilla, dentro de la sección "Corregir en grilla".
- **Auditoría previa:** botón "Ver ficha propuesta" en cada producto del panel de auditoría (cuando hay Modelo o SKU suficiente para construir la ficha).

## Actual / Propuesta

Un selector en la parte superior alterna entre:

- **Actual:** los valores que hoy están guardados en BD_PRODUCTOS.
- **Propuesta:** los valores con tus ediciones en memoria (sin guardar). Se actualiza en tiempo real mientras editas -- no hace falta cerrar y volver a abrir la vista previa.

Si no hay ediciones pendientes y la ficha no soporta "Editar en ficha" (ver abajo) para ese producto, "Propuesta" aparece deshabilitado. Si Actual y Propuesta son idénticos, se muestra el aviso "La ficha propuesta no tiene diferencias respecto a la actual" fuera del documento.

## Editar en ficha (fase 2026-08-29)

Disponible desde Editar un producto, Editar en grilla, Agregar e Híbrido -- **no** desde la Auditoría previa ni desde la ficha en su propia pestaña (`/ficha`), que siguen siendo de solo lectura.

1. Cambia a la vista **Propuesta**.
2. Pulsa **"Editar en ficha"** en la barra de herramientas (apagado por defecto). Actual pasa a estar oculto del selector mientras el modo está activo -- solo se puede editar la propuesta.
3. Los campos editables (Aplicación, Recomendaciones, Observaciones, las 31 parejas Campo/Valor, Características, Marca, Modelo, SKU, Descripción) se muestran con un borde discontinuo sutil. Escribe y sal del campo (Tab, clic fuera, o Enter) para confirmar el cambio -- se refleja de inmediato en el formulario/grilla y en la auditoría.
4. Un campo modificado muestra un botón "↺" para restaurarlo a su valor Actual. Las secciones (Especificaciones, Características) tienen su propio "Restaurar sección" cuando alguno de sus campos cambió.
5. **Deshacer/Rehacer** en la barra de herramientas -- funcionan igual que en la grilla (una edición confirmada = una entrada).
6. Vuelve a pulsar "Editar en ficha" para salir del modo en cualquier momento; tus cambios NO se pierden, siguen en el formulario/grilla como siempre.

Nº ORDEN, AVANCE, VIGENTE y FT. WEB nunca son editables desde la ficha (son calculadas por el servidor, igual que en el resto de la aplicación).

## Navegar entre productos

Si abriste la ficha desde un lote de varios productos (grilla, agregar, híbrido), aparece un selector "← Anterior / Siguiente →" y un menú desplegable para saltar directamente a otro producto del mismo lote.

## Zoom

- **−** / **+**: alejar/acercar en incrementos pequeños.
- **Ajustar al ancho**: escala la ficha para que quepa exactamente en el ancho disponible (útil en pantallas angostas).
- **100%**: tamaño real (1 punto del documento = 1 punto en pantalla).

El zoom es solo visual -- nunca cambia el contenido ni el diseño de la ficha, y funciona igual con el zoom del propio navegador.

## Errores y advertencias

Debajo de la ficha hay un panel separado (nunca dentro del documento reproducido) que muestra:

- **Especificaciones incompletas**: una pareja Campo/Valor con solo uno de los dos llenos. Cada una tiene un enlace "Ir al campo" que cierra la vista previa y te lleva directamente a esa especificación en el formulario o en la grilla.
- **Estado de la imagen**: si la imagen del producto no se encontró, está vacía o no se pudo leer.
- **Contenido que excede una página A4**: aviso informativo, la ficha nunca recorta el contenido.
- Errores/advertencias que ya calculó el servidor, cuando la ficha se abrió desde la auditoría previa.

## Imagen faltante

Si el SKU no tiene una imagen en el repositorio, la ficha muestra un recuadro con un ícono neutral y el texto "Imagen no disponible para el SKU {sku}" -- esto es solo una advertencia, nunca bloquea la edición, el alta ni la auditoría previa.

## Volver a la celda o al campo

Al hacer clic en "Ir al campo" desde el panel de errores, la vista previa se cierra automáticamente y el formulario/grilla hace scroll y enfoca la especificación correspondiente.

## Diferencia entre esta vista previa y guardar de verdad

La vista previa **nunca** modifica el Excel, nunca ejecuta la auditoría previa ni el dry-run por sí sola, y no tiene ningún botón de guardado real. Es exclusivamente una forma de revisar cómo se vería la ficha comercial antes o después de tus cambios. Para guardar (aún deshabilitado en esta etapa) o simular un guardado, sigue usando "Generar auditoría previa" y el panel de dry-run, como siempre.

## En PC

La vista previa ocupa un panel grande (o pantalla completa con el botón correspondiente), con scroll vertical si el contenido es más alto que la pantalla. `Escape` la cierra en cualquier momento.

## En celular

La ficha conserva su diseño de página completa (no se reorganiza en una versión "para celular", para no perder fidelidad con el documento real). Usa "Ajustar al ancho" para verla completa, o el zoom para leer partes específicas con más detalle, con desplazamiento vertical y horizontal según haga falta. En pantallas angostas, la grilla tipo Excel (Editar en grilla, Agregar, Híbrido) no está disponible -- usa el editor de un producto para abrir la ficha desde celular.

## Capa de revisión de errores exactos (fase UX 2026-08-06)

Cuando una pareja Campo/Valor está incompleta, la fila exacta aparece marcada dentro de la ficha (borde e icono, nunca solo color) -- desactivable con la casilla "Mostrar revisión en la ficha" sin alterar el documento comercial. El panel de errores, debajo de la ficha, detalla el número de pareja, la etiqueta y el valor reales, la severidad y un botón "Ir al campo" que desplaza y resalta la fila, además de enfocar el campo real del formulario o la celda de la grilla detrás. Ver `docs/TECHNICAL_SHEET_ERROR_REVIEW.md` para el detalle técnico completo.
