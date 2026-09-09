# Crear producto desde ZK cuando no existe en BD_PRODUCTOS (fase 2026-08-29)

Clasificación interna: **ADD_FROM_ZK**. Termina usando exactamente el mismo
pipeline que el modo ADD manual (`audit_service.preview_add` → `preview_service`
→ `safe_save_service`): no existe un segundo camino de escritura, solo una
forma distinta de rellenar la primera fila del borrador.

**Nada de esto escribe.** La resolución de identidad es de solo lectura;
crear el producto de verdad sigue pasando por preview → dry-run → commit, con
las mismas barreras (`WRITE_ENABLED`, `ALLOW_ORIGINAL_REPLACEMENT`, lock,
respaldo, verificación) que cualquier otro guardado.

---

## 1. Flujo

1. Una búsqueda por Modelo o SKU no encuentra nada en BD_PRODUCTOS.
2. El frontend consulta automáticamente `GET /api/products/zk-identidad`.
3. Si hay una coincidencia única en ZK: se ofrece **Crear desde ZK**.
4. Al pulsar, se abre `/productos/nuevo-desde-zk?modelo=...` (o `?sku=...`),
   que vuelve a llamar al mismo endpoint -- nunca reutiliza la respuesta de la
   búsqueda anterior como autoridad -- y arma un borrador ADD de una fila,
   precargado con los campos confiables de ZK, en `ProductExcelGrid` modo
   `ADD` (la misma grilla y el mismo "Editar en ficha" de Agregar/Híbrido).
5. El usuario completa el resto (Aplicación, Recomendaciones, Observaciones,
   Campo/Valor, Características).
6. Antes de auditar, se reconsulta `zk-identidad` con el Modelo/SKU **vigentes
   en la grilla** (pudieron editarse): si el producto se creó mientras tanto
   o la identidad cambió, se bloquea con el mensaje del servidor en vez de
   generar la auditoría.
7. `POST /api/audit/preview-add` (sin cambios) clasifica el producto como
   `NUEVO`, valida, y calcula CI/CJ/CK/CL exactamente como cualquier alta.
8. Dry-run sobre copia aislada + guardado real reutilizan `DryRunPanel` /
   `CommitPanel`, ya existentes.

Nunca se registra una fila en el XLSM por abrir el borrador: hasta el paso 8
todo vive en memoria del navegador y en la caché de lectura del servidor.

---

## 2. Resolución de identidad (`add_from_zk_service.py`)

Único punto de entrada: `resolver_identidad_zk(settings, modelo, sku)`. Reglas,
en orden:

1. Modelo y SKU vacíos los dos → `IDENTIDAD_INCOMPLETA`.
2. El Modelo o el SKU ya existen en BD_PRODUCTOS → `EXISTE_EN_BD` (nunca se
   llega a consultar ZK).
3. ZK_ORDENAMIENTO.xlsx no se puede leer → `ZK_NO_DISPONIBLE`.
4. El Modelo aparece más de una vez en ZK (TOTAL_ZK o SISTEMAS) →
   `MODELO_AMBIGUO_EN_ZK`. Nunca se elige la primera coincidencia.
5. El SKU aparece en más de un CODIGO distinto de ZK → `SKU_AMBIGUO_EN_ZK`.
6. Si se dieron los dos y cada uno resuelve a un CODIGO distinto →
   `MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS`.
7. Ninguno de los dos aparece en ZK → `NO_EXISTE_EN_BD_NI_ZK`.
8. Si no, hay una única identidad → `SOLO_EN_ZK_COINCIDENCIA_UNICA`, con los
   9 campos confiables en `datos`.

Nunca hace coincidencias aproximadas ni normaliza para decidir -- cuando no
puede decidir, bloquea y lo dice.

### Índice de SKU nuevo en `zk_consulta_service`

`CONSULTA` (y por tanto `ZKConsultaCache`) solo resolvía por CODIGO (columna
`modelo`/`CODIGO`). Faltaba poder entrar por SKU, así que se añadió
`ZKConsultaCache.sku_index: dict[str, list[str]]` (SKU normalizado → lista de
CODIGO de TOTAL_ZK que lo declaran), construido una vez junto con la carga
normal. Es una extensión del mismo lector, no un segundo lector de ZK.

### Búsqueda masiva con tipo "auto"

`resolver_identidad_zk_auto(settings, valor)` prueba primero el texto como
Modelo y, solo si ahí no hay ningún indicio, como SKU. Nunca llama al
resolutor combinando Modelo=valor y SKU=valor a la vez para una entrada de
lote: esa combinación está reservada para "confirmar que este Modelo y este
SKU pertenecen al mismo registro" (borrador ya identificado), y usarla aquí
generaría falsos `MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS` por coincidencias
de columnas sin relación entre sí.

---

## 3. Datos precargados desde ZK

Los mismos 9 campos que ya demostró ACTUALIZAR DATA
(`zk_consulta_service.CONSULTA_FIELD_SOURCES`, sección
`docs/UPDATE_DATA_FIELD_MAPPING.md`): Modelo, SKU, Descripción corta, Marca,
Código familia, Familia, Código subfamilia, Subfamilia, L.Negocio y Orden.

**Nunca** se toman de ZK: Aplicación, Recomendaciones, Observaciones,
Campo1..31/Valor1..31, Características, ni CI/CJ/CL. CI lo calcula
`hybrid_service.reserve_norden` (máximo Nº ORDEN + 1, provisional en el
preview, revalidado en el guardado -- el mismo mecanismo que cualquier ADD).
CJ/CK/CL salen de `avance_service`/`vigente_service`/`ft_web_service`, los
mismos módulos que ya usa el guardado de una fila.

---

## 4. API

`GET /api/products/zk-identidad?modelo=&sku=` -- único endpoint nuevo, de
solo lectura, sin rate limit propio (mismo router que `/api/products`,
protegido por sesión como el resto). Reconstruye la identidad siempre en el
servidor: el frontend nunca envía un `datos` de ZK como autoridad, solo
Modelo/SKU como texto de búsqueda.

`GET /api/products/search-bulk` (existente) gana un campo opcional `zk` en
cada resultado con `estado == "NO_ENCONTRADO"`, con la misma resolución --
nunca cambia `estado` ni el contrato existente.

No hay endpoint de alta propio: el guardado real sigue siendo
`POST /api/audit/preview-add` → `/api/save/dry-run` → `/api/save/commit`.

---

## 5. Frontend

- `SearchPage` (`IndividualSearch`): tras una búsqueda exacta sin resultados,
  consulta `zk-identidad` y muestra "Crear desde ZK" solo si es
  `SOLO_EN_ZK_COINCIDENCIA_UNICA`; para el resto, el mensaje del servidor.
- `SearchPage` (`BulkSearch`): cada fila `NO_ENCONTRADO` muestra un badge
  ("Solo en ZK", "Modelo ambiguo en ZK", ...) y, cuando aplica, un enlace
  "Crear desde ZK" directo con el Modelo ya resuelto.
- `CreateFromZkPage` (`/productos/nuevo-desde-zk`, carga diferida como
  Agregar/Híbrido/Grilla por usar AG Grid): borrador de una fila con etiqueta
  "Nuevo desde ZK", lista de campos precargados vs. pendientes,
  `ProductExcelGrid` modo `ADD` + "Editar en ficha" (mismo overlay que
  Agregar/Híbrido/Grilla, vía `ProductExcelGridHandle`), `AuditPreviewPanel` y
  `DryRunPanel` (que ya incluye `CommitPanel`) reutilizados sin cambios.

---

## 6. Pendientes (deliberadamente no construidos en esta fase)

- **Alta/edición múltiple desde ZK en un solo lote**: `CreateFromZkPage` arma
  un borrador de una fila a la vez, que es el flujo que pide el encargo
  (sección 2). Seleccionar varias filas "Solo en ZK" de la búsqueda masiva y
  abrirlas juntas en una grilla de varias filas nuevas sería una vista
  distinta -- se dejó fuera para no construir una feature nueva disfrazada de
  extensión.
- **Exportar filas "Solo en ZK" con el exportador existente**: el exportador
  reconstruye productos desde BD_PRODUCTOS por `workspace_id`; una fila
  "Solo en ZK" no es un producto de BD_PRODUCTOS, así que no encaja en ese
  pipeline sin uno nuevo. Se dejó fuera por el mismo motivo que el punto
  anterior.
- **Detalle por producto con navegación anterior/siguiente** dentro del
  borrador: no aplica todavía porque el borrador es de un solo producto.

Ninguno de estos pendientes bloquea el flujo principal del encargo (búsqueda
→ detectar solo-en-ZK → crear borrador → completar → auditar → dry-run →
guardado real con el pipeline existente).
