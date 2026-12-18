# Fichas técnicas de otras marcas

Pedido de Jhordy, 2026-12-03. En Fichas TOGroup hay dos pestañas: **TOTAL y JADEVER** (lo de siempre, con scraping) y
**Otras marcas** (todo lo demás, sin scraping). La marca sale de ZK. Ver también [[CAPTURA_FUENTES_EQUIPO]] y
[[AISTUDIO_CEREBRO]].

## Cómo se usa

1. Se elige un packing que CCA **terminó de revisar** (`packings`: solo «Revisado CC»).
2. Salen los modelos de otras marcas **con fotos y sin ficha** (`lista`): no están en la base, o están sin ninguna
   pareja Campo/Valor (bandera `sin_especificaciones` de `pending_flags`). Los -SP- no entran. Los que CCA no fotografió
   se cuentan aparte.
3. Por modelo: una **nota** de texto libre (se guarda sola) y las **fotos escogidas** de tres grupos: Producto (ALLI),
   Manual (MAN) y Especificaciones (ESPEC). Nada viene escogido. Peso y medida se llenan con lo que midió CCA.
   **Varios de una vez** (2026-12-03): se marcan en la lista «Sin ficha» (o «Elegir todos los listos») y «Enviar a la
   cola». Van de a 4 por pedido (`POR_PEDIDO`) porque preparar las fotos de uno toma 1-2 s y el proxy corta a los 26. Uno
   con la nota sin guardar no sale: lo dice.
4. **Vista previa** de lo que recibe la IA y envío. Mínimo: una foto de Producto **y** (nota o una foto de
   Especificaciones). Sin peso o medida solo se avisa.
5. La ficha se revisa y va a la grilla (`useEnviarAGrilla`) o al alta desde ZK si no está en la base. Nunca guarda sola.
   **Varias de una vez** (2026-12-12): «Elegir todas las fichas listas» y «Enviar a grilla o alta». Las que están en la
   base van a la grilla, las que no al alta, y si hay de los dos, a Packing revisión completa.

## Decisiones

- **La nota es por producto y por packing**: un dato puede cambiar de una llegada a otra. Vive en la tabla
  `fichas_otras_marcas` de la base auxiliar, nunca en la carpeta de captura. La escribe el administrador.
- **«Usar un packing anterior»** (`traer`): él elige nota, Producto, Manual o Especificaciones. La nota va debajo de la
  suya (por defecto) o la reemplaza. Las fotos son **prestadas, nunca copiadas**: copiarlas pintaría de verde el modelo
  y las metería en los informes del packing nuevo.
- Las fotos se escogen por versión (`mtime_ns`), no por posición: si CCA reordena, sigue escogida la misma; si la cambia,
  deja de estar escogida.
- **Peso y medida nunca se inventan**: vacíos, la IA los separa de la nota (`peso_y_medida_de_la_ia` solo llena lo vacío).
- **Contradicciones**: mandan las fotos; si sigue la duda, «Decide tú» (la auditoría de siempre). No se responde sola:
  `_debe_responder_auditoria_por_fotos` devuelve False para estas fichas.
- **En «Decide tú» no se puede reenviar**: primero se responde; con la ficha lista sí se cambia la nota y se reenvía.
- **Una pregunta no para la cola con Gemini** (2026-12-03): cada conversación es un archivo aparte, así que
  `_aplicar_respuesta` no reserva la IA (`reservado_para`) si la conversación es `gemini://`. Con Copilot sí la reserva.
- **«En la IA» y «En cola» son distintos**: `lista` manda `en_cola`, y `textoEnIa` dice por cuál modelo va la IA, en qué
  paso está, o por qué está en pausa.

## Cómo está hecho

- `fichas_otras_marcas_service`: `enviar` arma los PDF con lo escogido en `BIGDATA/FICHAS_OTRAS_MARCAS/<lote>` (no es una
  captura) y deja un lote `modo="otras_marcas"` en la cola de siempre. Ese modo no aparece en «scrapeados», «reutilizables»
  ni «último lote» de la otra pestaña.
- Plantilla propia (`TEMPLATE_OTRAS_MARCAS`, editable en la pestaña): agrega las etiquetas MEDIDA y PESO, que el lector
  solo acepta con `otras_marcas=True`. Las fichas de TOTAL y JADEVER no cambian.
- Pantalla: `OtrasMarcasTab`, `OtrasMarcasModeloPanel`, `OtrasMarcasVentanas`. Lo escrito que no llegó al servidor queda en
  el navegador y se vuelve a intentar. Un aviso de la campanita abre esta pestaña en su modelo.

## Límites conocidos

- Si dos personas escriben a la vez la nota del mismo modelo, gana el último guardado.
- Un manual importado en PDF se usa entero: no se escogen sus páginas.
