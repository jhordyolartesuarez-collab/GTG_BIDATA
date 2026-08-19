# Plan de convivencia: archivo legacy vs. archivo administrado por GTG.BIDATA

> **ACTUALIZADO 2026-08-07: la convivencia ya es real.** El archivo nuevo fue
> incorporado y GTG.BIDATA lo administra en producción (ver
> `docs/ACTUALIZAR_DATA.md` sección 14). Los riesgos descritos más abajo dejaron de
> ser hipotéticos: **desde hoy existen dos archivos distintos en el mismo servidor**,
> y el legacy sigue en uso activo por el equipo SAFARI.
>
> La comunicación al equipo y la fecha de corte para dejar de editar el legacy
> **siguen sin ejecutarse** y requieren una decisión del usuario.
>
> **Segundo caso de convivencia, nuevo:** `ZK_ORDENAMIENTO.xlsx` también existe ahora
> por duplicado — el del equipo en la carpeta padre y el que consume GTG.BIDATA en
> `BD_MEJORADA`. Al incorporarlo se verificó que ambos son **funcionalmente idénticos**
> (0 códigos, campos o estados distintos; solo reempaquetado de Excel), pero el de la
> carpeta padre puede cambiar en cualquier momento. **Republicar ZK es una operación
> separada y explícita**, nunca automática ni mezclada con la actualización del XLSM.

Documento de propuesta en su parte no ejecutada. Ninguna acción pendiente se realiza
sin autorización explícita separada.

## Los dos archivos durante la transición

| | Legacy | Nuevo (GTG.BIDATA) |
|---|---|---|
| Ruta | `\\192.168.2.30\Productos SAFARI - Informacion\Información de datos técnicos.xlsm` | `\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\Información de datos técnicos.xlsm` |
| Estado confirmado (2026-08-07) | En uso activo real por el equipo SAFARI (modificado `2026-08-05 18:00:35`, **sin cambios tras el despliegue**) | **Incorporado y en producción** desde el corte de las 06:55:18 |
| Quién lo edita | El equipo SAFARI, directamente en Excel | GTG.BIDATA, exclusivamente vía el pipeline seguro |
| Protección en código | `production_path_guard.LEGACY_EXCEL_PATH` lo rechaza como origen/destino, en cualquier modo | `PRODUCTION_ROOT` + `ENFORCE_PRODUCTION_PATH_GUARD` exigen que viva ahí |

## Riesgos identificados

1. **Usuarios editando el legacy después de crear la copia nueva**: cualquier
   cambio hecho directamente en Excel sobre el legacy, después de que
   GTG.BIDATA ya empezó a operar sobre el archivo nuevo, se pierde -- no hay
   sincronización automática entre ambos, ni la habrá (decisión explícita:
   "no fusionar cambios automáticamente").
2. **Divergencia entre ambos**: sin una fecha de corte clara y comunicada,
   los dos archivos divergen silenciosamente y nadie puede decir cuál es
   "la verdad" en un momento dado.
3. **Confusión sobre cuál es oficial**: dos archivos con el mismo nombre en
   la misma carpeta padre (uno dentro de `BD_MEJORADA`, otro fuera) es un
   riesgo real de que alguien (persona o script) abra/edite el equivocado.
   Mitigado en código por `production_path_guard`, pero **no mitigado para
   humanos abriendo Excel directamente** -- eso requiere comunicación, no
   código.
4. **Cambios de ZK**: `ZK_ORDENAMIENTO.xlsx` es una fuente compartida e
   independiente de ambos archivos -- un cambio ahí afecta el cálculo de
   VIGENTE para AMBOS mundos por igual, sin relación con cuál de los dos
   XLSM esté "vigente" como fuente oficial de productos.
5. **Doble mantenimiento**: mientras ambos archivos coexistan, cualquier
   corrección de datos debe decidirse conscientemente en cuál de los dos se
   aplica -- nunca asumir que aplicarla en uno la propaga al otro.

## Política operativa propuesta (secuencial, cada paso requiere autorización explícita del usuario cuando corresponda)

1. **Establecer una fecha/hora de corte** explícita y comunicada, a partir
   de la cual el legacy deja de considerarse la fuente activa para nuevas
   ediciones.
2. **Copia final desde la fuente aprobada**: el archivo nuevo dentro de
   `BD_MEJORADA` se crea a partir del XLSM **local** autorizado (Etapa B del
   runbook), verificado por hash -- nunca copiado directamente del legacy en
   ese momento salvo que se decida explícitamente que el legacy es la fuente
   más actualizada (a evaluar caso por caso, no asumido aquí).
3. **Declarar el nuevo archivo como fuente administrada por GTG.BIDATA** --
   desde ese momento, todas las ediciones vía la aplicación ocurren ahí.
4. **Dejar el legacy en solo lectura, o renombrarlo, únicamente con
   autorización posterior explícita** -- ninguna de las dos acciones se
   ejecuta como parte de esta fase ni de la incorporación inicial.
5. **Comunicar al equipo** cuál archivo debe utilizarse a partir de la fecha
   de corte -- fuera del alcance de este proyecto de software, es una acción
   organizacional.
6. **No fusionar cambios automáticamente** entre legacy y el archivo nuevo,
   en ningún sentido -- ninguna herramienta de este proyecto lo intentará.
7. **Registrar cualquier modificación tardía detectada en el legacy**
   (metadatos -- nombre/tamaño/fecha de modificación, nunca contenido
   completo) como evidencia de que alguien siguió editándolo después de la
   fecha de corte, para poder decidir con datos si hace falta reconciliar
   manualmente.

## Qué NO se hizo en esta fase

- No se modificaron permisos de ningún archivo.
- No se renombró ni movió el legacy.
- No se estableció ninguna fecha de corte real.
- No se copió el archivo nuevo a `BD_MEJORADA`.
- No se comunicó nada al equipo SAFARI.

## Verificación técnica ya disponible para cuando se ejecute esta política

- `production_path_guard.validate_write_target` ya rechaza el legacy como
  origen/destino de escritura, en cualquier modo, en cuanto
  `LEGACY_EXCEL_PATH` se configure.
- `production_readiness_service.check_readiness` reporta explícitamente si
  la barrera de ruta está activa y si el legacy está siendo rechazado
  correctamente -- una forma de auditar, en cualquier momento futuro, que la
  separación entre ambos archivos sigue siendo efectiva a nivel de código.
