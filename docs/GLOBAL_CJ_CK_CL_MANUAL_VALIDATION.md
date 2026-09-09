# Validación manual de la copia migrada CJ / CK / CL

## Estado: **APROBADA** (candidata 2, 2026-08-25)

| Copia | Resultado |
|---|---|
| Candidata 1 — `…_VALIDACION_20260824_173207.xlsm` | **RECHAZADA** (2026-08-25). Excel mostró «Modificar vínculos → Error: no se ha encontrado el origen». Se conserva como evidencia. |
| **Candidata 2 — `…_VALIDACION_2_SIN_VINCULOS_20260825_085048.xlsm`** | **APROBADA** (2026-08-25). Abrió sin aviso de reparación, sin ventana de vínculos y sin solicitud de actualizarlos. |

Causa del rechazo y qué se eliminó:
[EXTERNAL_LINKS_REMOVAL.md](EXTERNAL_LINKS_REMOVAL.md).

**Durante la validación, producción no se modificó.** Se aplicó después, el
2026-08-25, con autorización explícita: el hash productivo pasó de
`17720BEC…2A7299` a `E48E12A1…1BC1D7C8` (ver «Después de validar»).

---

## El archivo vigente

```
C:\Users\Intel\Documents\BD_MEJORADA\temp\migracion_cjckcl\GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_2_SIN_VINCULOS_20260825_085048.xlsm
```

| | |
|---|---|
| Tamaño | 2.444.656 bytes |
| SHA-256 | `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8` |
| Operación que la generó | `8ae16752a9394df2aec88aa5e1c75007` |
| Operación que la aplicó | `49f509c37cb24791a35def13788c7798` (`COMPLETED`) |

**Este archivo es la copia candidata, no el archivo productivo** — aunque su
contenido es, desde el 2026-08-25, el que tiene producción.

## Qué se validó (2026-08-25)

- **Sin aviso de reparación**, **sin ventana «Modificar vínculos»**, **sin
  solicitud de actualizar vínculos**.
- CJ / CK / CL sin fórmulas — la barra de fórmulas nunca empieza con `=`.
- CI (`Nº ORDEN`) intacta.
- Tabla `data` presente, rango `A1:CL7623`.
- `BY4060` = `Regletas - Disco de 40T`.
- Filas representativas correctas (2, 34, 66, 1238, 4060, 4743, 7237, 7623).
- Proyecto VBA presente (`Alt+F11`).
- Sin `#REF!` ni `#N/A`.
- **Ninguna función visible afectada** por la eliminación del vínculo a LISTA DE
  PRECIOS ni del nombre definido `Tabla1`.

La copia se cerró **sin guardar**.

## Pasos (para repetir la validación o validar una copia futura)

1. **Cierra el XLSM productivo** si lo tienes abierto en Excel.
2. Abre **únicamente la copia candidata**.
3. **Confirma que Excel no muestra ningún aviso**: ni de reparación
   («contenido ilegible», «registros quitados»), ni de vínculos. Si aparece
   alguno, **detente** y avísalo: invalida la candidata.
4. Comprueba en **Datos → Consultas y conexiones → Modificar vínculos**: debe
   estar **deshabilitado** (el libro ya no tiene vínculos externos).
5. Ve a la hoja `BD_PRODUCTOS` y revisa estas filas:

   | Fila | Modelo | Qué debe verse |
   |---|---|---|
   | 2 | primera fila | CJ vacío · CK `VIGENTE` · CL `SI` |
   | 34 | `8500B EA` | CJ **`Faltan medidas.`** (antes `Falta medidas, `) · CL `NO` |
   | 66 | — | CJ vacío · CL `SI` (era maestra de fórmula compartida) |
   | 1238 | `BS-SF115` | CJ `Campo6 contiene "30-300A", pero Valor6 está vacío.` · CL **`NO`** (antes `SI`) |
   | 4060 | `TS526043` | BY `Regletas - Disco de 40T` · CJ vacío · CK `VIGENTE` · CL `SI` |
   | 7237 | `TY817` | CK **`VIGENTE`** (antes la caché decía `DESCONTINUADO`) |
   | 4743 | `8100B-S/24` | SKU 24928 · CK `VIGENTE` · CL `SI` |
   | 7623 | última fila | CJ vacío · CK `VIGENTE` · CL `SI` |

6. **La comprobación clave:** haz clic en cualquier celda de **CJ (AVANCE)**,
   **CK (VIGENTE)** y **CL (FT. WEB)** y mira la barra de fórmulas. **No debe
   empezar con `=`.** Atajo: `Ctrl+`` alterna "mostrar fórmulas"; con él
   activado, CJ:CL no deben mostrar ninguna.
7. **CI (Nº ORDEN)** igual que siempre: números correlativos, sin huecos nuevos,
   sin ceros.
8. La **tabla `data`** sigue existiendo: haz clic dentro de los datos; debe
   aparecer «Diseño de tabla» con el rango `A1:CL7623`.
9. **Datos normales**: descripciones, marcas, especificaciones y características
   como siempre. Sin `#REF!`, sin `#N/A`, sin celdas corridas de columna.
10. **Macros presentes**: `Alt+F11` abre el editor de VBA con el proyecto
    completo.
11. *(comprueba la mejora nueva)* escribe algo en una celda de la fila 7624 para
    extender la tabla: **CJ/CK/CL deben quedar vacías**, ya no se autorrellenan
    con la fórmula heredada. Deshaz con `Ctrl+Z`.
12. **Cierra sin guardar.** Si Excel pregunta, responde **No**. Y **nunca la
    guardes sobre el archivo productivo**.

## Qué cambia a propósito respecto del libro productivo

- **2.785 celdas de CJ** dicen lo mismo con otra redacción:
  `"Falta medidas, "` → `"Faltan medidas."`. Es la redacción que GTG.BIDATA ya
  escribe cada vez que se guarda un producto.
- **15 celdas de CJ** pasan de vacío a tener un pendiente: la fórmula legacy solo
  revisaba `Campo1`/`Valor1`, la regla revisa las 31 parejas.
- **15 celdas de CL** pasan de `SI` a `NO`, consecuencia directa de lo anterior.
- **3 celdas de CK** pasan de `DESCONTINUADO` a `VIGENTE`: la fórmula mostraba
  un valor cacheado que quedó atrás respecto de `ZK_ORDENAMIENTO.xlsx`.
- **Los dos vínculos externos desaparecen** (ZK y LISTA DE PRECIOS), junto con
  el nombre definido `Tabla1` y las tres fórmulas de columna calculada de la
  tabla. Ninguno tenía uso vivo; ver
  [EXTERNAL_LINKS_REMOVAL.md](EXTERNAL_LINKS_REMOVAL.md) §5.

Detalle por fila en
`reports/global_calculated_columns_migration/8ae16752a9394df2aec88aa5e1c75007/audit_rows.json`.

## Después de validar

La validación manual quedó **aprobada**, y con esa aprobación el usuario
autorizó la fase 2. **La candidata 2 se aplicó a producción el 2026-08-25**
(operación `49f509c37cb24791a35def13788c7798`, `COMPLETED`).

| | |
|---|---|
| Hash productivo anterior | `17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299` |
| **Hash productivo vigente** | `E48E12A115880AAE37C171AF21EE43B63E423B1886E4F92450F167CF1BC1D7C8` |
| Respaldo verificado | `backups/migracion_cjckcl_20260825_125846/` |

Sigue sin existir endpoint ni botón productivo: la aplicación se hizo con
`backend/scripts/aplicar_candidata_a_produccion.py`, que exige la palabra
exacta `CONFIRMAR`. **Para revertir**, el respaldo es un libro completo y
verificado por hash.

## Si necesitas revertir

La migración **ya está aplicada**. Para volver al estado anterior está el
respaldo completo y verificado por hash en
`backups/migracion_cjckcl_20260825_125846/`: se restaura con el mismo
mecanismo a la inversa (copiar al temporal del recurso SMB y `os.replace`),
comprobando después que el hash vuelve a ser `17720BEC…2A7299`.

Una copia candidata que se descarte sí puede borrarse sin más: son evidencia,
no producción.
