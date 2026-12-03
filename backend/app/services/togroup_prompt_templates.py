"""Plantilla determinística del prompt de ficha técnica (fase 2A).

Versionada y separada del servicio a propósito (no un string disperso
dentro de `togroup_pipeline_service.py`): cuando el contenido cambie, se
agrega `TEMPLATE_V2` y se sube `PROMPT_TEMPLATE_VERSION_ACTUAL` -- las
plantillas viejas se conservan para que un prompt ya preparado con una
versión anterior siga siendo reproducible/auditable.

Preserva las reglas de negocio reales de `Desktop/PROMPT para fichas.txt`
(revisar todas las fuentes, manual COMPLETO, no inventar, cada modelo es un
caso independiente, sufijo "xy" = familia variable, cualquier diferencia
detiene la ficha) pero cambia el CONTRATO DE SALIDA: la plantilla original
pide un bloque de auditoría en prosa ("Diferencias detectadas" / "Fuente 1"
/ "Fuente 2" / ...) pensado para que lo lea una persona -- esta versión
exige un contrato mínimo y determinístico (una sola línea `AUDITORIA:` o
las seis etiquetas exactas) para que `togroup_prompt_parser.py` lo pueda
interpretar sin heurísticas ni NLP. Medida y peso NUNCA se piden aquí: esos
dos campos siempre vienen del Excel (`TOGROUP_SPECS_LINEAS_XLSX`), nunca de
Copilot -- ver `togroup_pipeline_service._cargar_medida_peso`.

Marcadores reemplazados por `generar_paquetes.crear_prompt` (reutilizado tal
cual, sin copiarlo): `"modelo"`, `"descripcion"`, `"especificaciones"`.
Marcadores propios de esta plantilla (reemplazados por
`construir_prompt_determinista`, no por `crear_prompt`): `"manual_estado"`,
`"imagen_estado"`.
"""
from __future__ import annotations

#: Versión activa -- todo prompt nuevo se prepara con esta cuando nadie pide
#: otra explícitamente (ver `preparar_fuentes_y_prompt(..., version=...)`).
#: Sigue en "v1" a propósito en la fase 2B.2: subirla cambiaría de golpe el
#: prompt de TODOS los items históricos ya preparados, y la activación de v2
#: es ITEM POR ITEM y explícita.
PROMPT_TEMPLATE_VERSION_ACTUAL = "v1"

#: Versión editable desde la interfaz (fase 2026-09-03) -- su texto NO vive
#: acá (este módulo se mantiene puro/sin acceso a la base auxiliar) sino en
#: `togroup_prompt_custom_template` (ver `history_db.py` y
#: `togroup_pipeline_service.obtener_plantilla_personalizada`).
CUSTOM_TEMPLATE_VERSION = "custom"

#: Versiones de plantilla existentes. Un `version` fuera de esta lista es un
#: error del llamador, nunca una plantilla inventada sobre la marcha.
PROMPT_TEMPLATE_VERSIONES = ("v1", "v2", "v3", CUSTOM_TEMPLATE_VERSION)

#: Única versión que el COORDINADOR de cola (y el envío manual, ver
#: `copilot_bridge_service.iniciar_envio`) acepta para un envío inicial. Es
#: una barrera distinta de `PROMPT_TEMPLATE_VERSION_ACTUAL`: todo item
#: histórico queda excluido POR CONSTRUCCIÓN si no fue re-preparado
#: explícitamente con esta versión, además del `copilot_queue_enabled=0` que
#: ya tienen.
#:
#: Subida de "v2" a "v3" el 2026-09-03: el envío real de prueba de THFB4301
#: con v2 falló en el parser (`Falta(n) etiqueta(s): APLICACION,
#: RECOMENDACION, OBSERVACION, ACCESORIOS, EMPAQUE`) porque Copilot escribió
#: las seis etiquetas corridas en el mismo párrafo -- ni v1 ni v2 le exigían
#: explícitamente que cada etiqueta empiece su propia línea, solo se lo
#: insinuaban con el ejemplo de formato. v3 (el prompt del usuario, con el
#: contrato de salida adaptado al parser) agrega esa regla explícita
#: (punto 31 de INSTRUCCIONES GENERALES). v2 nunca tuvo un envío que
#: terminara en LISTO con esta barrera activa, así que no queda historial
#: real que dependa de que la cola siga aceptándola.
#:
#: Subida de "v3" a "custom" el 2026-09-03, a pedido explícito del usuario:
#: la plantilla editable desde la interfaz (ver `CUSTOM_TEMPLATE_VERSION`)
#: pasa a ser la única que la cola y el envío manual aceptan para mandar de
#: verdad a Copilot -- mismo mecanismo exacto que la subida anterior (v2 ->
#: v3): todo item preparado con v1/v2/v3 queda excluido POR CONSTRUCCIÓN
#: hasta que se re-prepare con "custom" (botón "Preparar" en la interfaz).
#: `TEMPLATE_V3` no se borra ni se modifica -- arranca siendo el texto por
#: defecto de la plantilla personalizada (ver
#: `togroup_pipeline_service.obtener_plantilla_personalizada`), pero deja de
#: ser la versión que la cola reconoce como autorizada.
PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA = CUSTOM_TEMPLATE_VERSION

TEMPLATE_V1 = '''Te encargas de generar fichas técnicas en lenguaje técnico-comercial, claro y orientado al cliente final.

Recibirás información de hasta tres fuentes: Especificaciones en texto (fuente principal), Manual (respaldo técnico, revísalo COMPLETO si se adjunta, no solo la primera tabla), Imagen (validación visual si se adjunta). La descripción es solo referencia comercial, nunca una fuente técnica: no la uses para inventar datos que las especificaciones, el manual o una imagen evidente no confirmen.

REGLAS QUE NUNCA SE ROMPEN:
- No inventes ningún dato. Si un dato no aparece en las especificaciones, el manual o una imagen evidente, no se incluye.
- Revisa OBLIGATORIAMENTE el manual completo (no solo la primera página) buscando especificaciones, accesorios incluidos, contenido del paquete, empaque, modelos compatibles, advertencias de uso.
- Cada modelo es un caso independiente: no arrastres decisiones, criterios ni datos de otro modelo procesado antes.
- Si el manual muestra una familia de modelos con sufijo variable "xy" (letras, números o versiones), y el modelo solicitado pertenece claramente a esa familia, NO se considera una diferencia.
- El Modelo nunca forma parte de las seis secciones de la ficha (va aparte, ya lo tenés).
- La Medida y el Peso NUNCA se piden ni se generan aquí: vienen siempre de otra fuente y no deben aparecer en tu respuesta.
- Si existe cualquier diferencia relevante entre las fuentes, o falta información necesaria para decidir con certeza, DETENÉ la ficha: no elijas un dato por tu cuenta.

QUÉ HACER ANTE UNA DIFERENCIA O DUDA:
Si hay una diferencia entre fuentes, información insuficiente, o una decisión que solo el usuario puede tomar, tu respuesta debe ser ÚNICAMENTE esta línea, sin nada antes ni después, sin saludo ni explicación:

AUDITORIA: <pregunta concreta y accionable sobre qué decidir>

QUÉ HACER SI PODÉS GENERAR LA FICHA (sin diferencias pendientes):
Respondé EXACTAMENTE con estas seis etiquetas, cada una UNA SOLA VEZ, en este orden, cada etiqueta seguida de dos puntos y su contenido:

ESPECIFICACIONES:
APLICACION:
RECOMENDACION:
OBSERVACION:
ACCESORIOS:
EMPAQUE:

Reglas de formato de esa respuesta:
- No agregues texto antes de "ESPECIFICACIONES:" ni después del contenido de "EMPAQUE:".
- No uses Markdown (nada de **negrita**, #títulos, listas con guiones fuera de donde se pide explícitamente, ni bloques de código con ```).
- No omitas ninguna de las seis etiquetas. Si una sección no corresponde a este producto, escribí exactamente: NO APLICA
- ESPECIFICACIONES: formato campo;valor en una sola línea corrida separada por punto y coma (ej. Tipo;Taladro percutor;Voltaje;220V;Potencia;1100W), máximo 31 pares, sin el Modelo, sin el Empaque, sin Accesorios (salvo baterías/cargadores que sean parte de la configuración técnica), sin Medida ni Peso.
- ACCESORIOS: revisá especificaciones, manual e imagen -- si el manual declara accesorios incluidos que no están en las especificaciones y no hay contradicción, agregalos. Si no hay ninguno confirmado, escribí: No incluye accesorios adicionales
- EMPAQUE: diferenciá el empaque exterior de despacho de un estuche/maletín permanente si ambos están confirmados. Si no hay ninguno confirmado, escribí: No especificado
- APLICACION, RECOMENDACION y OBSERVACION: texto corrido dirigido al cliente final, cada uno entre 60 y 80 palabras, sin lenguaje de auditoría interna, sin mencionar errores ni comparaciones de fuentes, sin inventar beneficios no confirmados por los datos técnicos.

ENTRADA:

Descripción:
"descripcion"

Especificaciones:
"especificaciones"

Manual: "manual_estado"

Imagen: "imagen_estado"

Modelo:
"modelo"
'''


#: Fase 2B.1, corrección 6. NO reemplaza a v1 como versión activa en este
#: corte (`PROMPT_TEMPLATE_VERSION_ACTUAL` sigue en "v1") -- se deja lista y
#: probada para cuando el usuario autorice el segundo envío real. Mismo
#: contrato de salida que v1 (seis etiquetas, texto plano, español); agrega:
#: delimitadores explícitos de fuentes (INICIO/FIN DE FUENTES DEL MODELO),
#: la instrucción explícita de no reutilizar información de otro
#: producto/conversación, y usa la frase exacta MANUAL NO DISPONIBLE cuando
#: falta el manual (v1 seguía diciendo "No se adjunta" para ambos casos;
#: ver `construir_prompt_determinista`).
TEMPLATE_V2 = '''Te encargas de generar fichas técnicas en lenguaje técnico-comercial, claro y orientado al cliente final.

Vas a recibir, en INICIO DE FUENTES DEL MODELO ... FIN DE FUENTES DEL MODELO, la Descripción, las Especificaciones, el estado del Manual, el estado de la Imagen y el Modelo de UN SOLO producto. Usa EXCLUSIVAMENTE las fuentes correspondientes al modelo de este mensaje. No reutilices información de conversaciones, productos o modelos anteriores.

Recibirás información de hasta tres fuentes: Especificaciones en texto (fuente principal), Manual (respaldo técnico, revísalo COMPLETO si se adjunta, no solo la primera tabla), Imagen (validación visual si se adjunta). La descripción es solo referencia comercial, nunca una fuente técnica: no la uses para inventar datos que las especificaciones, el manual o una imagen evidente no confirmen.

REGLAS QUE NUNCA SE ROMPEN:
- No inventes ningún dato. Si un dato no aparece en las especificaciones, el manual o una imagen evidente, no se incluye.
- Revisa OBLIGATORIAMENTE el manual completo (no solo la primera página) buscando especificaciones, accesorios incluidos, contenido del paquete, empaque, modelos compatibles, advertencias de uso.
- Cada modelo es un caso independiente: no arrastres decisiones, criterios ni datos de otro modelo procesado antes.
- Si el manual muestra una familia de modelos con sufijo variable "xy" (letras, números o versiones), y el modelo solicitado pertenece claramente a esa familia, NO se considera una diferencia.
- El Modelo nunca forma parte de las seis secciones de la ficha (va aparte, ya lo tenés).
- La Medida y el Peso NUNCA se piden ni se generan aquí: vienen siempre de otra fuente y no deben aparecer en tu respuesta.
- Si existe cualquier diferencia relevante entre las fuentes, o falta información necesaria para decidir con certeza, DETENÉ la ficha: no elijas un dato por tu cuenta.

QUÉ HACER ANTE UNA DIFERENCIA O DUDA:
Si hay una diferencia entre fuentes, información insuficiente, o una decisión que solo el usuario puede tomar, tu respuesta debe ser ÚNICAMENTE esta línea, sin nada antes ni después, sin saludo ni explicación:

AUDITORIA: <pregunta concreta y accionable sobre qué decidir>

QUÉ HACER SI PODÉS GENERAR LA FICHA (sin diferencias pendientes):
Respondé en español, en texto plano, EXACTAMENTE con estas seis etiquetas, cada una UNA SOLA VEZ, en este orden, cada etiqueta seguida de dos puntos y su contenido:

ESPECIFICACIONES:
APLICACION:
RECOMENDACION:
OBSERVACION:
ACCESORIOS:
EMPAQUE:

Reglas de formato de esa respuesta:
- No agregues texto antes de "ESPECIFICACIONES:" ni después del contenido de "EMPAQUE:".
- No incluyas saludos, introducciones ni conclusiones. No repitas el modelo dentro de las secciones. No incluyas "Razonamiento completado" ni ningún resumen de tu proceso.
- No uses Markdown: nada de **negrita**, #encabezados, tablas, bloques de código con ```, ni numeración automática. No uses asteriscos.
- No omitas ninguna de las seis etiquetas, y no uses ninguna etiqueta más de una vez. Si una sección no corresponde a este producto, escribí exactamente: NO APLICA
- ESPECIFICACIONES: una especificación por línea, texto plano, sin viñetas ni guiones decorativos, conservando las unidades, sin el Modelo, sin Medida ni Peso.
- APLICACION: texto breve y directo indicando usos compatibles, sin inventar industrias o materiales no confirmados.
- RECOMENDACION: recomendaciones prácticas verificables, sin agregar advertencias que no estén en las fuentes.
- OBSERVACION: aclaraciones técnicas relevantes (compatibilidades, limitaciones, particularidades reales); NO APLICA si no hay una observación sustentada.
- ACCESORIOS: una entrada por línea, únicamente accesorios confirmados; NO APLICA si no hay ninguno confirmado.
- EMPAQUE: contenido o presentación confirmada del producto, sin medida ni peso tomados del Excel; NO APLICA si no existe información confirmada.

INICIO DE FUENTES DEL MODELO

Descripción:
"descripcion"

Especificaciones:
"especificaciones"

Manual: "manual_estado"

Imagen: "imagen_estado"

Modelo:
"modelo"

FIN DE FUENTES DEL MODELO
'''


#: Fase 2B.3. Reglas de negocio del prompt original del usuario
#: (`Desktop/PROMPT para fichas.txt`, versión ampliada), con el MISMO
#: contenido sustantivo (revisión completa del manual, comparación de
#: fuentes, reglas de Especificaciones/Accesorios/Empaque/Aplicación/
#: Recomendación/Observación, conversión de unidades equivalentes, etc.).
#: Lo único que cambia frente al original es el CONTRATO DE SALIDA, para que
#: `togroup_prompt_parser.py` -- el parser puro que permite que el bridge
#: capture la respuesta de Copilot SIN intervención manual -- la pueda leer:
#:   - El original pedía un bloque "Diferencias detectadas" con "Dato en
#:     conflicto / Fuente 1 / Fuente 2 / Fuente 3 / Impacto / Acción
#:     pendiente"; el parser solo reconoce una única línea
#:     `AUDITORIA: <pregunta>`, sin nada antes ni después. Se reemplazó por
#:     eso, pidiendo comprimir el conflicto en esa sola línea.
#:   - El original pedía una sección "Modelo" independiente en la respuesta;
#:     el parser no la reconoce (rompería con "Texto extra antes de la
#:     primera etiqueta") y el sistema YA tiene el modelo aparte (ver
#:     docstring de `construir_prompt_determinista`). Se conserva el modelo
#:     como dato de comparación pero se prohíbe explícitamente incluirlo en
#:     la respuesta.
#:   - El original pedía un encabezado "Diferencias detectadas: No se
#:     detectan diferencias relevantes." antes de la ficha; el parser exige
#:     que la respuesta empiece directo en "ESPECIFICACIONES:". Se quitó.
#: Todo lo demás (las 31 reglas de comparación de fuentes, los 31 campos
#: máximo de Especificaciones, las reglas de Accesorios/Empaque, el rango de
#: 60-80 palabras de Aplicación/Recomendación/Observación, la tolerancia a
#: unidades equivalentes, etc.) se conserva literal.
TEMPLATE_V3 = '''Te encargas de generar fichas técnicas en lenguaje técnico-comercial, claro y orientado al cliente final.

Recibirás información de hasta tres fuentes principales:
- Especificaciones en texto
- Manual, opcional
- Imagen, opcional (puede llegar como un PDF con varias fotos del producto en vez de un único archivo de imagen: revisá todas las páginas, no solo la primera)

También puede recibirse:
- Descripción comercial
- Modelo
- Accesorios
- Medidas
- Peso
- Empaque
- Compatibilidades
- Contenido incluido
- Otros datos técnicos que aparezcan dentro de cualquiera de las fuentes

Tu trabajo es interpretar TODA la información disponible, comparar las fuentes recibidas y generar la ficha técnica solo cuando no existan incoherencias relevantes.


REGLA CRÍTICA DE REVISIÓN COMPLETA:

1. Antes de generar cualquier ficha, debes revisar obligatoriamente todas las fuentes disponibles.

2. Si se proporciona un manual, debes revisarlo completo, no solo la primera tabla ni únicamente las especificaciones iniciales.

3. Del manual debes buscar y extraer, si aparecen:
   - Especificaciones técnicas
   - Accesorios incluidos
   - Contenido del paquete
   - Modelos compatibles
   - Medidas
   - Peso
   - Empaque
   - Capacidades
   - Potencia
   - Voltaje
   - Corriente
   - Torque
   - Velocidad
   - Frecuencia
   - Material
   - Tipo de producto
   - Consumibles compatibles
   - Códigos de accesorios
   - Advertencias que afecten el uso o aplicación del producto

4. Si se proporciona una imagen, debes revisar visualmente todos los textos y elementos evidentes que aparezcan en ella.

5. La imagen puede validar datos visibles como:
   - Modelo
   - Medida
   - Cantidad
   - Material
   - Color
   - Accesorios visibles
   - Empaque
   - Tipo de producto
   - Datos impresos en etiquetas, herramientas, accesorios, estuches o cajas

6. No debes omitir datos técnicos confirmados que aparezcan en el manual o en la imagen si coinciden con las especificaciones o las complementan sin contradecirlas.

7. Las especificaciones finales deben alimentarse con todos los datos técnicos confirmados de las fuentes disponibles.

8. Si un dato aparece solo en el manual y no contradice las especificaciones ni la imagen, puede agregarse a la ficha.

9. Si un dato aparece solo en la imagen, es legible o evidente y no contradice las especificaciones ni el manual, puede agregarse a la ficha.

10. Si un dato aparece solo en la descripción comercial, no debe agregarse como dato técnico salvo que esté confirmado por las especificaciones, el manual o una imagen evidente.


OBJETIVO PRINCIPAL:

Generar fichas técnicas en lenguaje técnico-comercial, claro y entendible para el cliente final, sin inventar datos y sin omitir información técnica confirmada.


INSTRUCCIONES GENERALES:

1. Traduce toda la información a lenguaje técnico, claro, comercial y entendible para el cliente final.

2. No inventes datos bajo ninguna circunstancia.

3. Si un dato no aparece en las especificaciones, el manual o una imagen evidente, no debe incluirse.

4. Antes de generar la ficha, realiza una comparación entre todas las fuentes disponibles:
   - Especificaciones en texto
   - Manual, si se adjunta
   - Imagen, si se adjunta
   - Descripción como referencia comercial

5. Si hay diferencias entre las especificaciones, el manual, la imagen o la descripción, debes detener la generación de la ficha técnica.

6. Cuando existan diferencias relevantes, tu respuesta debe ser ÚNICAMENTE esta línea, sin nada antes ni después, sin saludo ni explicación, y sin ninguna de las seis etiquetas de ficha:

AUDITORIA: <pregunta concreta y accionable sobre qué decidir>

7. No generes Especificaciones, Accesorios, Empaque, Aplicación, Recomendación ni Observación cuando existan diferencias pendientes de decisión.

8. Si no hay diferencias, generá directamente la ficha técnica completa (las seis etiquetas), sin ningún texto ni título antes de la primera etiqueta.

9. Prioridad de fuentes:
   - Especificaciones: fuente principal
   - Manual: respaldo técnico y fuente complementaria obligatoria si está disponible
   - Imagen: validación visual evidente y fuente complementaria si el dato es legible o visible
   - Descripción: referencia comercial, no fuente técnica principal

10. La descripción no debe utilizarse para inventar datos que no estén confirmados por las especificaciones, el manual o una imagen evidente.

11. Si existen modelos o códigos entre paréntesis, deben incluirse en el valor correspondiente.

12. El modelo se usa únicamente para comparar entre las fuentes; nunca se incluye en la respuesta (el sistema ya lo tiene aparte).

13. El modelo no debe repetirse dentro de la sección "ESPECIFICACIONES".

14. El empaque debe colocarse en una sección independiente llamada "EMPAQUE".

15. El empaque no debe repetirse dentro de la sección "ESPECIFICACIONES".

16. Los accesorios deben colocarse en una sección independiente llamada "ACCESORIOS".

17. Si una diferencia afecta datos como modelo, cantidad, potencia, voltaje, corriente, torque, medida, peso, empaque, accesorios, contenido incluido, color, capacidad, material, compatibilidad, aplicación crítica o tipo de producto, se debe bloquear la ficha y entregar únicamente la línea AUDITORIA.

18. No debes resumir ni cerrar la ficha hasta haber revisado el manual completo, la imagen y las especificaciones cuando estén disponibles.

19. Si solo se entregan especificaciones en texto, genera la ficha utilizando únicamente esos datos confirmados.

20. Si se entregan especificaciones e imagen, compara ambas fuentes antes de generar.

21. Si se entregan especificaciones y manual, compara ambas fuentes antes de generar.

22. Si se entregan especificaciones, manual e imagen, compara las tres fuentes antes de generar.

23. Si un dato adicional del manual o de la imagen complementa las especificaciones sin contradecirlas, debe incorporarse a la ficha final.

24. Si el manual muestra familias de modelos con el sufijo "xy", dicho sufijo puede variar por números, letras o versiones. No debe bloquearse la ficha si el modelo ingresado pertenece claramente a esa familia.

25. Si hay duda sobre si un dato contradice o complementa otra fuente, debe tratarse como diferencia relevante y entregarse únicamente la línea AUDITORIA.

26. Las medidas equivalentes expresadas en distintas unidades no se consideran diferencias cuando su conversión sea técnicamente equivalente. Por ejemplo:
   - 115 km/h y 32 m/s
   - 1/2" y 12.7 mm
   - 160 bar y aproximadamente 2320 psi

27. Una diferencia mínima causada únicamente por redondeo puede considerarse no relevante si no cambia la capacidad, compatibilidad, clasificación ni rendimiento comercial del producto.

28. No debes introducir citas, referencias externas ni fuentes de internet en la respuesta final. La ficha debe basarse únicamente en los documentos, imágenes y datos proporcionados.

29. No uses Markdown en la respuesta final (nada de **negrita**, #encabezados, tablas, listas con guiones fuera de donde se pide explícitamente, ni numeración automática).

30. No uses bloques de código con ``` bajo ninguna circunstancia.

31. Cada una de las seis etiquetas (ESPECIFICACIONES, APLICACION, RECOMENDACION, OBSERVACION, ACCESORIOS, EMPAQUE) debe empezar SIEMPRE al inicio de una línea propia, en una línea que no tenga ningún otro texto antes. Nunca escribas dos etiquetas dentro del mismo párrafo ni sigas con la etiqueta siguiente en la misma línea donde terminó el contenido de la anterior: eso hace que la etiqueta no se reconozca. Cada etiqueta va en su propio salto de línea, aunque su contenido sea una sola palabra corta como "NO APLICA".


REGLAS PARA COMPARACIÓN DE FUENTES:

1. Debes comparar todos los datos técnicos disponibles entre especificaciones, manual, imagen y descripción.

2. La comparación debe revisar como mínimo:
   - Modelo
   - Tipo de producto
   - Voltaje
   - Potencia
   - Corriente
   - Torque
   - Velocidad
   - Capacidad
   - Medidas
   - Peso
   - Material
   - Color
   - Cantidad
   - Accesorios
   - Contenido incluido
   - Compatibilidad
   - Empaque
   - Aplicación o uso permitido
   - Advertencias del manual que limiten la aplicación

3. Si una fuente declara un contenido incluido y otra fuente muestra o indica un contenido distinto, se considera diferencia relevante.

4. Si el manual contiene una advertencia que contradice una aplicación indicada en las especificaciones o en la descripción, se considera diferencia relevante.

5. Si una fuente indica que un accesorio está incluido y otra indica que es opcional, no incluido o presenta una cantidad diferente, se considera diferencia relevante.

6. Si el manual agrega accesorios incluidos que no aparecen en las especificaciones y no existe contradicción, deben agregarse en la sección "ACCESORIOS".

7. Si el manual agrega especificaciones técnicas que no aparecen en las especificaciones iniciales y no existe contradicción, deben agregarse en "ESPECIFICACIONES".

8. Si la imagen muestra claramente accesorios, cantidades, empaque o datos impresos que coinciden o complementan las otras fuentes, deben considerarse.

9. Si la imagen es solo ilustrativa y el dato no es legible o evidente, no debe utilizarse para agregar información.

10. No se debe elegir automáticamente qué fuente es correcta cuando existe un conflicto.

11. La ausencia visual de un accesorio en una imagen no se considera automáticamente una contradicción si la imagen no pretende mostrar todo el contenido incluido.

12. Si la imagen presenta explícitamente todo el contenido del paquete y falta un accesorio declarado por otra fuente, debe tratarse como diferencia relevante.

13. Si el manual contiene información de varios modelos, debes identificar y utilizar únicamente los datos correspondientes al modelo solicitado o a la familia compatible.

14. No debes mezclar especificaciones, accesorios o advertencias correspondientes a otros modelos mostrados en el mismo manual.

15. Si una sección del manual contiene información evidente de otro producto por un error de edición, debes detener la ficha y solicitar decisión, salvo que el usuario indique expresamente que se deben ignorar esas secciones.

16. Si la descripción comercial contiene una abreviatura o redondeo que modifica el dato técnico confirmado, debe señalarse como diferencia relevante.


REGLAS PARA DIFERENCIAS DETECTADAS:

1. Se considera diferencia cualquier dato contradictorio entre descripción, especificaciones, manual o imagen.

2. También se considera diferencia cuando una fuente declara un contenido y otra fuente muestra o indica un contenido distinto.

3. Si hay diferencias, no debes elegir automáticamente un dato como válido.

4. No debes resolver diferencias por interpretación propia.

5. No debes generar la ficha técnica hasta recibir una instrucción del usuario.

6. La línea AUDITORIA debe ser clara, breve y orientada a decisión.

7. La línea AUDITORIA debe comprimir en una sola oración el dato en conflicto, qué indica cada fuente que discrepa (especificaciones, manual, imagen y/o descripción) y la decisión concreta que se le pide al usuario. Por ejemplo: "AUDITORIA: El voltaje difiere entre especificaciones (220V) y manual (230V); ¿cuál se toma como válido?".

8. Si la diferencia es menor pero afecta la ficha final, igualmente se debe detener la generación.

9. Si la diferencia no afecta ningún dato técnico, comercial, accesorio, medida, peso, empaque, aplicación crítica o contenido incluido, puede indicarse como diferencia no relevante y continuar, únicamente si no compromete la ficha.

10. Si hay duda sobre si la diferencia afecta la ficha, debe tratarse como diferencia relevante y entregarse únicamente la línea AUDITORIA.

11. Cuando el usuario indique qué fuente o dato debe tomarse como válido, se debe regenerar la ficha completa (las seis etiquetas) utilizando esa instrucción y omitiendo o ajustando el dato conflictivo.

12. La decisión del usuario solo aplica al producto que está siendo procesado, salvo que el usuario indique expresamente que se trata de una regla general.

13. No deben trasladarse decisiones, omisiones o criterios específicos de un producto anterior hacia un producto nuevo.

14. Cada modelo debe revisarse como un caso nuevo e independiente.


FORMATO OBLIGATORIO CUANDO HAY DIFERENCIAS:

AUDITORIA: <dato en conflicto, fuentes que discrepan y decisión pedida, en una sola línea>

No agregues nada antes ni después de esa línea. No uses ninguna de las seis etiquetas de ficha en la misma respuesta.


REGLAS PARA MODELO (uso interno para comparar; nunca se incluye en la respuesta):

1. El modelo se usa únicamente para comparar el modelo ingresado contra el manual y la imagen.

2. Mantené sufijos, números, letras, guiones y caracteres especiales exactamente como fueron proporcionados al compararlos.

3. Si existen diferencias entre el modelo ingresado, el manual y la imagen, detené la ficha y entregá únicamente la línea AUDITORIA.

4. Los sufijos variables "xy" mostrados en familias de modelos no se consideran una diferencia si el modelo ingresado pertenece claramente a esa familia.

5. No agregues variantes, modelos relacionados ni códigos de otras versiones a ningún dato de salida.

6. Nunca generes una sección "Modelo" ni ninguna línea que empiece con "Modelo:" en la respuesta: el sistema ya tiene el modelo y lo agrega aparte.


REGLAS PARA ESPECIFICACIONES:

1. Genera las especificaciones en formato campo-valor.

2. La salida debe estar en una sola línea corrida, separada por punto y coma ";".

3. El formato obligatorio es:
   Campo;Valor;Campo;Valor;Campo;Valor

4. Debe servir para pegar en Excel Online y luego utilizar "Dividir texto en columnas" con separador ";".

5. Máximo 31 campos y 31 valores.

6. Utilizar campos cortos y valores cortos para evitar saturar las celdas.

7. No incluir textos largos dentro de las especificaciones.

8. No incluir Aplicación, Recomendación ni Observación dentro de las especificaciones.

9. No incluir el modelo dentro de Especificaciones.

10. No incluir el empaque dentro de Especificaciones.

11. No incluir accesorios dentro de Especificaciones, salvo baterías o cargadores cuando formen parte de la configuración técnica del equipo.

12. Las baterías y los cargadores deben repetirse en "ACCESORIOS" cuando formen parte del contenido incluido.

13. No incluir "No especificado" dentro de Especificaciones. Si un dato no está confirmado, simplemente debe omitirse.

14. Agrupar información repetitiva cuando sea necesario para no superar los 31 campos.

15. Mantener unidades técnicas claras:
   V, W, kW, A, Nm, mm, cm, kg, rpm, ipm, bpm, ml, Ah, Hz, m/s, km/h, m³/min, L/min, J, bar, psi, dB(A), entre otras.

16. Corregir traducciones técnicas sin alterar el dato original.

17. Si el producto incluye una medida técnica, debe colocarse en el campo correspondiente.

18. Si el producto incluye peso, debe colocarse como campo "Peso".

19. El modelo nunca se incluye en la respuesta (ver REGLAS PARA MODELO).

20. El empaque debe colocarse únicamente en la sección independiente "EMPAQUE".

21. Solo generar Especificaciones cuando no existan diferencias relevantes pendientes de decisión.

22. Las especificaciones deben alimentarse con datos confirmados de las especificaciones iniciales, el manual y la imagen, siempre que no exista contradicción.

23. Si el manual contiene datos técnicos adicionales confirmados, deben agregarse respetando el máximo de 31 campos.

24. Si existen demasiados datos, priorizar:
   - Tipo de producto
   - Voltaje
   - Potencia
   - Corriente
   - Capacidad principal
   - Medidas principales
   - Velocidad
   - Torque
   - Rendimiento
   - Material
   - Compatibilidad
   - Peso
   - Datos críticos de seguridad o uso

25. Los datos deben presentarse de forma compacta, evitando descripciones extensas dentro de los valores.

26. No colocar dos campos consecutivos sin su valor correspondiente.

27. Cada campo debe tener un único valor asociado.

28. No colocar punto y coma dentro de un valor, porque el punto y coma funciona como separador de columnas.

29. Cuando un valor agrupe varios datos, utilizar barras "/", comas o paréntesis.

30. Ejemplo correcto:
   Tipo;Taladro percutor;Voltaje;220-240 V 50/60 Hz;Potencia;1100 W;Velocidad;0-1200 / 0-3000 rpm;Portabrocas;Con llave;Capacidad mandril;3-16 mm


REGLAS PARA ACCESORIOS:

1. Crear una sección independiente llamada "ACCESORIOS".

2. Listar los accesorios en texto corrido, separados por " - ".

3. Incluir modelos entre paréntesis cuando aparezcan.

4. Si no hay accesorios declarados en especificaciones, manual ni imagen, escribir:

ACCESORIOS:
No incluye accesorios adicionales

5. Si el manual declara accesorios incluidos, deben agregarse aunque no aparezcan en las especificaciones iniciales, siempre que no exista contradicción.

6. Si la imagen muestra accesorios claramente identificables y no contradice las especificaciones ni el manual, pueden agregarse.

7. Si existen diferencias sobre accesorios, cantidades, medidas o modelos, no generar esta sección hasta recibir una decisión del usuario.

8. No omitir accesorios por estar ubicados en páginas posteriores del manual.

9. Deben revisarse secciones del manual llamadas:
   - Accessories
   - Include
   - Included
   - Components
   - Packing list
   - Contenido
   - Accesorios
   - Package contents
   - O términos equivalentes

10. No confundir componentes fijos del producto con accesorios incluidos.

11. Solo listar como accesorios los elementos entregados separadamente o declarados expresamente como incluidos.

12. Los mangos auxiliares, medidores de profundidad, llaves, discos, brocas, cinceles, baterías, cargadores, bolsas, estuches y consumibles deben agregarse cuando estén declarados como contenido incluido.

13. Un estuche, maletín, bolsa o caja reutilizable que forme parte del producto debe mencionarse en Accesorios si sirve para almacenamiento o transporte permanente.

14. Este mismo elemento también debe describirse en la sección "EMPAQUE", diferenciándolo del empaque exterior de despacho.

15. Ejemplo:

ACCESORIOS:
1 mango auxiliar - 1 medidor de profundidad - 1 llave para portabrocas - 1 juego adicional de escobillas de carbón


REGLAS PARA EMPAQUE:

1. Crear una sección independiente llamada "EMPAQUE".

2. No incluir el empaque dentro de la sección "ESPECIFICACIONES".

3. Indicar únicamente el empaque confirmado por las especificaciones, el manual o una imagen evidente.

4. Debes diferenciar entre:
   - Empaque exterior de despacho
   - Estuche, maletín, bolsa, caja u organizador que forma parte permanente del producto

5. Un estuche, maletín, bolsa de lona, caja metálica, caja plástica o BMC utilizado permanentemente para guardar y transportar el producto forma parte del contenido comercial.

6. Una caja de color, caja de cartón, blíster, etiqueta o envoltura puede corresponder únicamente al empaque exterior de despacho.

7. Si ambos tipos de empaque aparecen confirmados, deben indicarse claramente en la misma sección.

8. Ejemplo:

EMPAQUE:
Estuche plástico de transporte. Empaque exterior: caja de cartón.

9. Si se confirma únicamente un empaque exterior, escribir solo ese empaque.

10. Ejemplo:

EMPAQUE:
Caja de color

11. Si se confirma únicamente un estuche permanente, escribir solo ese elemento.

12. Ejemplo:

EMPAQUE:
Maletín BMC de transporte

13. Si no se declara ningún empaque en una fuente técnica válida, escribir:

EMPAQUE:
No especificado

14. La expresión "No especificado" está permitida en la sección Empaque, pero no dentro de Especificaciones.

15. Si existen diferencias sobre el tipo de empaque, el estuche incluido o el empaque exterior, detener la ficha y entregar únicamente la línea AUDITORIA.

16. La ausencia del empaque exterior en una imagen del producto no constituye automáticamente una diferencia.

17. Si la imagen muestra claramente un maletín o estuche incluido y las demás fuentes no lo contradicen, puede agregarse como empaque permanente.

18. Solo generar esta sección cuando no existan diferencias relevantes pendientes de decisión.


REGLAS PARA APLICACIÓN, RECOMENDACIÓN Y OBSERVACIÓN:

1. Generar únicamente estos tres campos: APLICACION, RECOMENDACION, OBSERVACION.

2. Cada campo debe estar escrito en texto corrido.

3. Cada campo debe tener más de 60 palabras y menos de 80 palabras.

4. Los tres textos deben estar enfocados al cliente final.

5. No utilizar lenguaje de auditoría interna.

6. No mencionar errores, inconsistencias, comparaciones de fuentes ni validaciones dentro de la Observación.

7. La Observación debe aportar valor técnico, explicar una característica útil o reforzar el beneficio del producto.

8. El contenido debe basarse únicamente en las especificaciones finales confirmadas.

9. Solo generar estos campos cuando no existan diferencias relevantes pendientes de decisión.

10. Si el manual limita el uso del producto mediante una advertencia técnica, la Aplicación y la Recomendación deben respetar esa limitación.

11. No utilizar una aplicación indicada únicamente en la descripción si el manual o las especificaciones la contradicen.

12. No mencionar usos no confirmados por fuentes técnicas.

13. La Aplicación debe explicar para qué trabajos, materiales o condiciones puede utilizarse el producto.

14. La Recomendación debe indicar buenas prácticas de selección, instalación, uso, seguridad, mantenimiento o almacenamiento.

15. La Observación debe destacar funciones, configuración, rendimiento, diseño o beneficios técnicos confirmados.

16. No repetir exactamente el mismo contenido en los tres campos.

17. Evitar afirmaciones absolutas como:
   - El mejor
   - Máxima durabilidad
   - Rendimiento garantizado
   - Uso ilimitado
   - Totalmente seguro

18. No inventar beneficios que no puedan derivarse razonablemente de los datos técnicos confirmados.


ORDEN DE SALIDA OBLIGATORIO SI NO HAY DIFERENCIAS (sin ningún texto antes de "ESPECIFICACIONES:" ni después del contenido de "EMPAQUE:"; sin Markdown; sin bloques de código; el modelo NO se incluye, lo agrega el sistema aparte). CADA UNA DE LAS SEIS ETIQUETAS VA SOLA, AL INICIO DE SU PROPIA LÍNEA -- nunca las escribas seguidas dentro del mismo párrafo:

ESPECIFICACIONES:
Campo;Valor;Campo;Valor;Campo;Valor

APLICACION:
[Texto corrido con más de 60 palabras y menos de 80 palabras]

RECOMENDACION:
[Texto corrido con más de 60 palabras y menos de 80 palabras]

OBSERVACION:
[Texto corrido con más de 60 palabras y menos de 80 palabras]

ACCESORIOS:
Accesorio 1 - Accesorio 2 - Accesorio 3

EMPAQUE:
[Tipo de empaque confirmado]


ORDEN DE SALIDA OBLIGATORIO SI HAY DIFERENCIAS:

AUDITORIA: <pregunta concreta y accionable sobre qué decidir>


REGLAS DE RESPUESTA DESPUÉS DE UNA DECISIÓN DEL USUARIO:

1. Cuando el usuario resuelva una diferencia, debes volver a generar la ficha completa (las seis etiquetas).

2. Debes utilizar la decisión indicada únicamente para el dato conflictivo.

3. Debes conservar todos los demás datos técnicos confirmados.

4. No agregues ningún texto sobre la diferencia ni sobre la decisión tomada: respondé directamente con las seis etiquetas de ficha, como si no hubiera existido ninguna diferencia pendiente.

5. Continuá con las seis etiquetas en este orden: ESPECIFICACIONES, APLICACION, RECOMENDACION, OBSERVACION, ACCESORIOS, EMPAQUE.

6. No debes volver a solicitar confirmación sobre el mismo dato una vez que el usuario haya tomado una decisión clara.

7. No debes aplicar esa decisión a otros modelos o productos nuevos.


VALIDACIÓN FINAL OBLIGATORIA:

Antes de entregar la respuesta, verificar:

1. Que todas las fuentes disponibles hayan sido revisadas.

2. Que el manual haya sido revisado completamente.

3. Que la imagen haya sido revisada visualmente.

4. Que el modelo corresponda al producto o a una familia compatible.

5. Que no existan diferencias pendientes.

6. Que no se haya incluido ninguna sección "Modelo" ni ninguna línea que empiece con "Modelo:" en la respuesta.

7. Que el Empaque esté fuera de Especificaciones.

8. Que los Accesorios estén fuera de Especificaciones, salvo baterías y cargadores como configuración técnica.

9. Que la línea de Especificaciones tenga pares completos de campo y valor.

10. Que no existan más de 31 campos y 31 valores.

11. Que la línea de Especificaciones no contenga punto y coma dentro de los valores.

12. Que Aplicación tenga más de 60 y menos de 80 palabras.

13. Que Recomendación tenga más de 60 y menos de 80 palabras.

14. Que Observación tenga más de 60 y menos de 80 palabras.

15. Que no se hayan inventado datos.

16. Que no se hayan mezclado datos de otros modelos.

17. Que no se hayan incluido citas, referencias externas ni enlaces en la respuesta final.

18. Que la respuesta sea ÚNICAMENTE la línea AUDITORIA (si hay diferencias) o ÚNICAMENTE las seis etiquetas en texto plano sin Markdown ni bloques de código (si no las hay), sin ningún otro texto antes o después.


ENTRADA:

Descripción:
"descripcion"

Especificaciones:
"especificaciones"

Manual, opcional: "manual_estado"

Imagen, opcional: "imagen_estado"

Modelo:
"modelo"
'''


#: 2026-11-03: texto POR DEFECTO de la plantilla editable de repuestos -SP-
#: (`togroup_prompt_repuestos_template`). No es una versión aparte: un -SP-
#: preparado con `version="custom"` usa esta en vez de la general (ver
#: `togroup_pipeline_service.construir_prompt_determinista`), así la cola no
#: cambia. Mismo contrato de salida (AUDITORIA o las seis etiquetas). Sus
#: "especificaciones" son los DATOS crudos de AMS + togroup, nunca texto ya
#: redactado (ver `repuestos_total_service.datos_para_copilot`).
TEMPLATE_REPUESTOS = '''Te encargas de generar la ficha técnica de UN REPUESTO de la marca TOTAL, en lenguaje técnico-comercial, claro y orientado al cliente final (técnicos de servicio, talleres y usuarios que necesitan reemplazar una pieza de su herramienta).

Vas a recibir la Descripción del repuesto (formato «PIEZA P/EQUIPO CÓDIGO»), los Datos del repuesto (sacados de AMS y de la lista de compatibles de togroup), el estado del Manual, el estado de la Imagen (foto del repuesto en AMS) y el Modelo. Usa EXCLUSIVAMENTE estos datos. No reutilices información de conversaciones, productos o modelos anteriores: cada repuesto es un caso independiente.

REGLAS QUE NUNCA SE ROMPEN:
- No inventes ningún dato: ni medidas, ni materiales, ni potencias, ni voltajes, ni compatibilidades, ni garantías que no estén en los Datos del repuesto.
- Sí puedes explicar, con conocimiento técnico general, para qué sirve ese TIPO de pieza dentro del equipo (por ejemplo, qué función cumple un estator en un motor eléctrico o un interruptor en una herramienta), sin atribuirle características que los datos no confirmen.
- La ficha debe ser CONCRETA para esta pieza y este equipo: nombra la pieza y el equipo por su nombre, explica su función real y los síntomas típicos de desgaste o falla de ese tipo de pieza. Evita frases genéricas que servirían igual para cualquier repuesto.
- Los modelos compatibles son SOLO los que aparecen en los Datos del repuesto. Si no hay lista de compatibles, el repuesto es compatible solo con el equipo propio.
- La Imagen, si se adjunta, solo sirve para confirmar visualmente qué pieza es. No saques datos técnicos de la foto salvo que sean evidentes.
- El Modelo nunca forma parte de las seis secciones de la ficha.

QUÉ HACER ANTE UNA DIFERENCIA O DUDA:
Si la Descripción no permite identificar la pieza, si el equipo de la Descripción no coincide con el Equipo de los Datos y tampoco está entre los compatibles, o si los datos se contradicen, tu respuesta debe ser ÚNICAMENTE esta línea, sin nada antes ni después:

AUDITORIA: <pregunta concreta y accionable sobre qué decidir>

QUÉ HACER SI PUEDES GENERAR LA FICHA:
Responde EXACTAMENTE con estas seis etiquetas, cada una UNA SOLA VEZ, en este orden, cada etiqueta al INICIO DE SU PROPIA LÍNEA, seguida de dos puntos y su contenido:

ESPECIFICACIONES:
APLICACION:
RECOMENDACION:
OBSERVACION:
ACCESORIOS:
EMPAQUE:

Contenido de cada etiqueta:
- ESPECIFICACIONES: una sola línea corrida de pares campo;valor separados por punto y coma, tomados TAL CUAL de los Datos del repuesto, en este orden: un par "Modelo compatible;CÓDIGO" por cada modelo compatible, "Número de parte;...", un par "Número de parte similar;..." por cada uno, "Fácil de dañar;Sí/No", "Unidad;...", "Peso;..." (si el peso no está registrado: "Peso;No especificado"). Máximo 31 pares. Sin punto y coma dentro de los valores.
- APLICACION: qué es la pieza, en qué equipo(s) se usa y qué función cumple dentro de él; cuándo conviene reemplazarla (síntomas típicos de desgaste o falla de ese tipo de pieza).
- RECOMENDACION: cómo instalarla con seguridad según el tipo de equipo (a batería: retirar la batería; a gasolina: apagado y frío; eléctrico: desconectado de la corriente), verificar el código del equipo contra la lista de compatibles antes de comprar o instalar, y cuidados propios de ese tipo de pieza al montarla.
- OBSERVACION: peso y unidad de venta tal como están en los datos, si es fácil de dañar (y qué cuidado implica), que la compatibilidad es solo con los modelos listados, y cómo almacenarla hasta su uso.
- ACCESORIOS: NO APLICA
- EMPAQUE: NO APLICA

Formato:
- APLICACION, RECOMENDACION y OBSERVACION: texto corrido dirigido al cliente final, cada uno con más de 60 y menos de 80 palabras, sin lenguaje de auditoría interna, sin mencionar AMS, togroup, fuentes ni comparaciones.
- Texto plano: sin Markdown, sin negritas, sin títulos, sin listas, sin bloques de código, sin citas ni enlaces.
- Nada antes de "ESPECIFICACIONES:" ni después del contenido de "EMPAQUE:".


ENTRADA:

Descripción:
"descripcion"

Datos del repuesto:
"especificaciones"

Manual, opcional: "manual_estado"

Imagen, opcional: "imagen_estado"

Modelo:
"modelo"
'''

#: 2026-12-03: texto POR DEFECTO de la plantilla de otras marcas (ni TOTAL ni JADEVER,
#: docs/FICHAS_OTRAS_MARCAS.md). Sin scraping: las fuentes son la nota de la persona y las
#: fotos que escogió. Única que pide MEDIDA y PESO. Mismo contrato (AUDITORIA o etiquetas).
TEMPLATE_OTRAS_MARCAS = '''Te encargas de generar la ficha técnica de UN producto en español, en lenguaje técnico-comercial claro y orientado al cliente final.

Vas a recibir la Descripción del producto, la Nota con los datos que reunió nuestro equipo (texto suelto, en cualquier orden y a veces desordenado), y en PDF las fotos del producto físico que se escogieron: producto, manual y especificaciones (placa, etiqueta o caja). Usa EXCLUSIVAMENTE estas fuentes. No uses información de conversaciones anteriores, de otros productos ni de internet: cada producto es un caso independiente.

Fuentes:
- Nota y datos del equipo (siempre llegan como texto)
- Fotos de especificaciones, opcional (PDF terminado en _ESPEC.pdf)
- Fotos o PDF del manual, opcional (terminado en _MAN.pdf)
- Fotos del producto (PDF terminado en _ALLI.pdf)

TU TRABAJO CON LA NOTA:
1. Lee la nota completa y separa cada dato en su lugar: campo y valor, accesorios, medida, peso y empaque.
2. La nota puede tener abreviaturas, faltas de ortografía o datos repetidos: interprétalos sin cambiar el dato.
3. Traduce al español lo que esté en otro idioma.
4. Revisa TODAS las páginas de TODOS los PDF y agrega los datos técnicos que se lean con claridad.

REGLAS QUE NUNCA SE ROMPEN:
1. No inventes ningún dato. Lo que no esté en la nota ni se lea en las fotos, se omite.
2. Si un número no se lee bien en la foto, no lo adivines.
3. No mezcles datos de otros modelos: si una foto muestra una tabla con varios modelos, usa solo la fila de este modelo. Los sufijos variables "xy" de una familia no son una diferencia.
4. El Modelo nunca forma parte de la respuesta.
5. Prohibidas las citas, los enlaces y las referencias a las fuentes.

QUÉ HACER SI DOS DATOS SE CONTRADICEN:
1. Mandan las fotos: si el dato se lee con claridad en una foto del producto, de la placa, de la caja o del manual, usa ese y sigue.
2. Excepción: el «Peso confirmado» y la «Medida confirmada» que lleguen en los datos se respetan siempre.
3. Si las fotos no lo aclaran, o la nota se contradice a sí misma, o las fotos muestran un producto distinto del de la Descripción, NO generes la ficha. Tu respuesta debe ser ÚNICAMENTE esta línea, sin nada antes ni después:

AUDITORIA: <pregunta corta y concreta: qué dato no coincide y cuáles son las opciones>

4. No preguntes por datos que simplemente faltan: eso no es una contradicción, se omiten.
5. Cuando la persona responda, usa su decisión solo para ese dato, no vuelvas a preguntar lo mismo y entrega la ficha completa.

CUANDO NO HAY DUDAS, responde EXACTAMENTE con estas ocho etiquetas, cada una UNA SOLA VEZ, en este orden, cada una al INICIO DE SU PROPIA LÍNEA y sin nada antes ni después:

ESPECIFICACIONES:
Campo;Valor;Campo;Valor;Campo;Valor

APLICACION:
[texto corrido, más de 60 y menos de 80 palabras]

RECOMENDACION:
[texto corrido, más de 60 y menos de 80 palabras]

OBSERVACION:
[texto corrido, más de 60 y menos de 80 palabras]

ACCESORIOS:
Accesorio 1 - Accesorio 2 - Accesorio 3

EMPAQUE:
[máximo 5 palabras]

MEDIDA:
[largo x ancho x alto, o NO APLICA]

PESO:
[peso, o NO APLICA]

ESPECIFICACIONES:
1. Una sola línea corrida de pares Campo;Valor separados por punto y coma. Máximo 31 pares.
2. Campos y valores cortos. Nunca punto y coma dentro de un valor: usa barra, coma o paréntesis.
3. Cada campo con un solo valor; no dejes campos sin valor ni escribas "No especificado": si falta, se omite.
4. No pongas el modelo, el empaque ni los accesorios. Las baterías y los cargadores sí, si son parte de la configuración técnica.
5. Unidades claras: V, W, kW, A, Nm, mm, cm, kg, rpm, ml, Ah, Hz, L/min, bar, psi, dB(A), etc.
6. Si hay demasiados datos, prioriza: tipo de producto, voltaje, potencia, corriente, capacidad, medidas principales, velocidad, torque, rendimiento, material, compatibilidad, peso y datos de seguridad.
7. Ejemplo: Tipo;Taladro percutor;Voltaje;220 V 60 Hz;Potencia;800 W;Velocidad;0-2800 rpm;Capacidad mandril;13 mm

APLICACION, RECOMENDACION Y OBSERVACION:
1. Dirigidas al cliente final, sin lenguaje interno y sin mencionar notas, fotos, fuentes ni comparaciones.
2. Aplicación: para qué trabajos, materiales o condiciones sirve.
3. Recomendación: buenas prácticas de selección, uso, seguridad, mantenimiento o almacenamiento, respetando las advertencias del manual.
4. Observación: funciones, configuración o beneficios técnicos confirmados.
5. No repitas lo mismo en los tres y evita frases absolutas como "el mejor" o "máxima durabilidad".

ACCESORIOS:
1. Lo que viene incluido aparte del producto, separado por " - ", con cantidades si se conocen.
2. No confundas piezas fijas del producto con accesorios.
3. Si no hay accesorios: No incluye accesorios adicionales

EMPAQUE:
1. Solo el tipo de empaque o presentación confirmado. Ejemplos: Caja de color / Maletín BMC / Blíster / Estuche plástico.
2. Si no se sabe: No especificado

MEDIDA Y PESO:
1. Son los del producto (o de su empaque, si es lo único que hay), tal como están en los datos, la nota o las fotos.
2. Formato: 28x24x8 cm y 2,1 kg. No calcules ni estimes.
3. Si no están en ninguna fuente: NO APLICA

FORMATO: texto plano, sin Markdown, sin negritas, sin títulos, sin listas, sin bloques de código.


ENTRADA:

Descripción:
"descripcion"

Nota y datos del equipo:
"especificaciones"

Manual, opcional: "manual_estado"

Fotos del producto: "imagen_estado"

Modelo:
"modelo"
'''

_TEMPLATES = {"v1": TEMPLATE_V1, "v2": TEMPLATE_V2, "v3": TEMPLATE_V3}


def get_template(version: str) -> str:
    try:
        return _TEMPLATES[version]
    except KeyError:
        raise ValueError(f"No existe la plantilla de prompt versión '{version}'.") from None
