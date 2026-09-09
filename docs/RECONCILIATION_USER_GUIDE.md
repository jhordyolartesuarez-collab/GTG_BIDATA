# Guía: resolver un guardado que quedó pendiente

Para el administrador. No necesitas CMD, ni SQLite, ni entrar al servidor.
Todo se hace desde GTG.BIDATA, y funciona igual desde el celular.

## 1. "No se pudo guardar: el archivo está en uso"

Es el caso más común y **no es grave**: no se modificó nada, no se creó
respaldo ni archivo temporal, y tu auditoría sigue vigente.

1. Cierra Microsoft Excel **en todas las computadoras** que tengan abierto el
   archivo. Basta con que una lo tenga abierto.
2. Pulsa **Comprobar nuevamente**.
3. Mira los tres indicadores:
   - **Archivo disponible: Sí** → ya nadie lo tiene abierto.
   - **Fuente sin cambios: Sí** → nadie lo modificó mientras tanto.
   - **Auditoría vigente: Sí** → lo que revisaste sigue sirviendo.
4. Con los tres en **Sí**, vuelve a la auditoría y guarda.

Si **Fuente sin cambios: No**, alguien modificó el archivo. Tu auditoría ya no
corresponde al contenido actual: hay que generar una nueva. No es un error, es
la protección funcionando.

Puedes pulsar Comprobar nuevamente las veces que quieras. No crea operaciones
ni gasta la auditoría.

## 2. "Hay una operación pendiente de revisión"

Aparece un aviso en todas las pantallas y los guardados nuevos quedan
bloqueados. **Sigue funcionando todo lo demás**: iniciar sesión, el dashboard,
buscar, leer, el historial y el propio diagnóstico.

Ocurre cuando un guardado no pudo confirmar en qué estado quedó el archivo.
El sistema no adivina: prefiere bloquear y que lo revises.

### Cómo resolverlo

Pulsa **Revisar operación** (o entra por el menú → **Conciliación**). Verás un
asistente de cinco pasos:

| Paso | Qué responde |
|---|---|
| 1. Operación | quién, cuándo, en qué modo y qué evento la dejó pendiente |
| 2. Archivos | si el archivo se puede leer, si está abierto, si el respaldo y el temporal están sanos |
| 3. Comparación | **qué decía cada celda antes, qué debía decir, y qué dice hoy** |
| 4. Conclusión | el veredicto en lenguaje claro, la evidencia y los riesgos |
| 5. Conciliación | confirmar la decisión |

Puedes saltar directamente al paso que te interese: el resumen del veredicto
está visible en los cinco.

### Los cinco veredictos posibles

| Verás | Significa | Botón |
|---|---|---|
| ↩️ **Los cambios no fueron aplicados** | El archivo conserva su contenido anterior. Tu edición no llegó a escribirse. | Cerrar como NO aplicada |
| ✅ **Los cambios están aplicados y verificados** | Tu edición sí se escribió y se comprobó. | Conciliar como APLICADA |
| ⚠️ **Los cambios se aplicaron, pero el cierre falló** | El contenido es correcto; lo que falló fue registrar el final. | Conciliar como APLICADA |
| 🔄 **La restauración fue verificada** | Se intentó escribir, se revirtió, y la reversión se comprobó. | Confirmar restauración |
| ❓ **No hay evidencia suficiente** | No se puede demostrar qué pasó. | **Ninguno** |

Cuando el veredicto es ❓ **no aparece ningún botón**, y eso es intencional.
No existe "forzar" ni "ignorar" en ninguna parte del sistema. Anota la
**referencia de soporte** que muestra la pantalla y pide revisión técnica.

### Confirmar

En el paso 5:

1. Escribe **tu contraseña actual**. Es una segunda comprobación de identidad,
   aunque ya tengas la sesión abierta. Tienes unos minutos para terminar.
2. Escribe el **motivo**: qué verificaste antes de decidir. Queda en el
   historial con tu nombre.
3. Escribe la palabra **CONCILIAR** exactamente.
4. Pulsa el botón.

Esto **no modifica ningún archivo Excel**. Solo cierra la operación y libera
el bloqueo.

## 3. Después de resolver

Los guardados vuelven a funcionar, pero **la auditoría anterior ya no sirve**
—queda invalidada a propósito, se cierre como aplicada o como no aplicada—.
Si el cambio no se había aplicado y todavía lo quieres:

1. Vuelve al producto.
2. Genera una **auditoría nueva** (recalcula sobre el contenido actual).
3. Revísala y guarda.

## Desde el celular

Todo el flujo está pensado para 390 × 844: una sección por pantalla, botones
grandes, barra de acciones fija al pie, sin tablas anchas ni scroll lateral.
Los estados llevan icono **y** texto, no solo color. El detalle técnico está
plegado en "Ver información técnica" y puedes ignorarlo por completo.

## Lo que nunca vas a ver

Rutas del servidor, hashes completos, mensajes de Windows, trazas de Python,
contraseñas ni tokens. Si algo de eso aparece en pantalla, es un defecto:
repórtalo.

## Preguntas frecuentes

**¿Puedo pulsar "Comprobar nuevamente" muchas veces?**
Sí. No crea operaciones, no gasta la auditoría, no cambia nada.

**¿Y si se me cae el internet a mitad del diagnóstico?**
Vuelve a entrar. El diagnóstico se puede repetir sin consecuencias.

**¿Y si otro administrador resuelve la misma operación a la vez?**
Solo una resolución puede pasar. La segunda recibe un aviso claro.

**¿Y si el archivo cambia entre que miro la pantalla y pulso el botón?**
La resolución se rechaza y se te pide volver a revisar. El sistema nunca
resuelve sobre una realidad distinta de la que te mostró.
