# Guía: ACTUALIZAR DATA (sincronizar BD_PRODUCTOS con ZK)

Para el administrador, desde `/administracion/actualizar-data`. Funciona
igual desde el celular. Esta pantalla **nunca modifica** BD_PRODUCTOS por sí
sola: todo lo que hace hasta el ensayo aislado es lectura, comparación y
planificación. El único camino a un cambio real sigue siendo el guardado de
siempre (Fase 5 en adelante todavía no habilita ese último paso desde aquí).

## Qué compara esta pantalla

Nueve campos de cada producto (Sku, Descripción, Marca, Familia, Código
Familia, Subfamilia, Código Subfamilia, L.Negocio, Orden) contra lo que dice
`ZK_ORDENAMIENTO.xlsx` para ese mismo Modelo. **Nº ORDEN nunca se toca**: es
el correlativo interno, no un dato de ZK.

## 1. Analizar

Pulsa **Analizar cambios**. Es una operación de solo lectura — compara los
dos archivos y te muestra cuántos productos coinciden, cuántos difieren,
cuántos están solo en uno de los dos, y cuántos tienen algún problema (SKU
duplicado, familia ambigua, etc.).

## 2. Elegir el modo

| Modo | Qué incluye | Cuándo usarlo |
|---|---|---|
| **Solo cambios sustantivos** (por defecto) | Diferencias que cambian el DATO. | El caso normal: corregir lo que de verdad está mal. |
| **Solo normalizaciones** | Diferencias que son solo de FORMA (un cero inicial recuperado, mayúsculas, espacios). | Cuando quieres limpiar formato, sabiendo que son muchas más celdas. |
| **Cambios y normalizaciones** | Las dos cosas juntas. | Cuando ya revisaste ambas por separado y quieres todo de una vez. |

El conteo de cada tarjeta es **en vivo**: sale de comparar el archivo real en
este momento, nunca de una cifra fija.

## 3. Revisar y excluir

Debajo de las tres tarjetas puedes ver las celdas de ese modo, filtrarlas por
clasificación, y **excluir** productos puntuales con la casilla — un producto
excluido no desaparece de la lista, queda marcado y no entra en el plan.

**Ver detalle** abre un producto concreto y muestra, campo por campo, el valor
**Actual** y el **Propuesto**, con su clasificación. Desde ahí puedes moverte
con **Anterior** y **Siguiente** por los productos de la página sin volver a la
lista, e incluir o excluir el que estés viendo.

Los valores que no se ven en pantalla van rotulados a propósito: `(vacío)`,
`(espacio)` y `(sin dato en ZK)` son tres cosas distintas y conviene no
confundirlas antes de decidir.

## 4. Crear el plan

Pulsa **Crear plan inmutable**. A partir de aquí el plan queda **congelado**:
guarda exactamente qué celda, con qué valor antes y después, y con qué
política de vacío. Verás su identificador, cuántos productos y celdas
incluye, y los hashes del XLSM y de ZK en el momento de crearlo.

## 5. Auditoría final

**Ejecutar auditoría final** vuelve a comparar el plan contra el estado
ACTUAL de producción y de ZK — puede haber pasado tiempo desde que lo
creaste. Compara tres valores por celda: lo que había al auditar, lo que hay
ahora en producción, y lo que propone ZK.

- Si producción no se movió, o se movió al mismo valor que ya proponía ZK: no
  hay problema, la celda sigue aplicable (o ya no hace falta).
- Si producción se movió a **otro** valor distinto: es un **conflicto real**
  y esa celda queda bloqueada — no se pierde el resto del plan por eso.
- Si aparece un aviso de **CAMBIO_EXTERNO_NO_REGISTRADO**, alguien guardó el
  archivo por fuera de GTG.BIDATA en ese intervalo. No es lo mismo que una
  operación completada del sistema; solo te lo informa.

## 6. Ensayo aislado

**Ejecutar ensayo aislado** (Fase 5) prueba el plan de verdad, pero sobre una
**copia descartable** — nunca sobre el archivo productivo. Puedes pulsarlo
cuantas veces quieras: no gasta nada, no bloquea nada, no dura en ningún
lado más que el propio resultado.

Verás:

- **Resultado**: correcto, bloqueado por conflicto, sin cambios aplicables, o
  invariante rota (algo no cuadró — el ensayo se detiene y no cuenta como
  aplicado).
- **Celdas previstas / escritas / omitidas**, conflictos, y cuántas son
  cambios sustantivos frente a normalizaciones.
- Duración del ensayo. Medido contra el archivo real: **77 segundos** para las
  491 celdas del modo sustantivo (antes eran ~8 minutos; el escritor se
  optimizó el 2026-08-27). Con el modo de normalizaciones, que toca miles de
  filas, unos 6 minutos — no es que se haya colgado, sigue trabajando mientras
  diga "Ejecutando ensayo…".
- Si algo falló, la lista exacta de qué invariante no se cumplió.

## Lo que todavía no hace esta pantalla

No hay ningún botón que reemplace producción desde aquí, y no depende de
ninguna configuración: **el endpoint no existe**. El plan y su ensayo son
preparación.

> Corregido el 2026-08-27: esta guía afirmaba que `WRITE_ENABLED` y
> `ALLOW_ORIGINAL_REPLACEMENT` estaban «ambos en `false`». Es falso desde el
> primer despliegue productivo del 2026-08-07: los dos están en `true`, que es
> lo que permite el guardado normal de una fila. Lo que impide aplicar un plan
> de ACTUALIZAR DATA a producción no son esos interruptores, sino que no hay
> ruta que lo haga.

## Lo que nunca vas a ver

Rutas del servidor, ni el texto de una excepción de Python. Los hashes que sí
se muestran (del XLSM, de ZK, de la copia del ensayo) son evidencia, no
información sensible: identifican un estado exacto, no un dato del producto.

## Preguntas frecuentes

**¿El ensayo aislado puede dañar producción?**
No. Trabaja sobre una copia nueva que se borra al terminar. Nunca abre el
archivo real para escribir.

**¿Puedo repetir el ensayo después de excluir un producto?**
Sí — crea un plan nuevo con la exclusión y ensáyalo otra vez. Un plan ya
congelado no cambia; para excluir algo distinto hace falta uno nuevo.

**¿Por qué el modo por defecto es el más angosto?**
Porque la mayoría de las diferencias reales son de FORMATO (un cero inicial),
y aplicar catorce mil celdas de una vez es un riesgo de otra naturaleza que
corregir un puñado de datos. Normalizar es una decisión aparte, explícita.

**¿Qué significa "invariante rota" en el ensayo?**
Que algo que siempre debe cumplirse — Nº ORDEN intacto, Modelo/Sku intactos,
sin fórmulas, sin vínculos externos, etc. — no se cumplió en la copia
generada. No es un aviso menor: significa que ese plan, tal cual está, no
debería aplicarse todavía.
