# Seguridad de la exportación XLSX (fase 2026-08-25)

Complementa [PRODUCT_XLSX_EXPORT.md](PRODUCT_XLSX_EXPORT.md), que describe el
formato. Aquí solo lo que puede salir mal y por qué no sale.

---

## 1. La regla de fondo

> **La autoridad de una exportación es la tabla `exports` de SQLite. Nunca el
> archivo.**

El `.xlsx` está en el disco del usuario: sus celdas, sus hojas y su metadata
son editables. Cualquier diseño que confíe en lo que el archivo *dice* está
mal por construcción.

Lo que el archivo aporta es un `export_id`. Con él, el servidor recupera de su
propia base el hash del origen, las filas exportadas y sus valores. Un
`export_id` inventado simplemente no existe en la tabla.

Si algún día alguien escribe `if firma_valida: confiar_en_el_archivo`, **ese
es el error**.

---

## 2. La firma HMAC

`EXPORT_SIGNING_SECRET` + SHA-256 sobre una serialización canónica del
manifiesto (`json.dumps` con `sort_keys` y sin espacios). Formato versionado:
`v1:<hex>`. Comparación con `hmac.compare_digest` (tiempo constante).

### Qué protege

Detectar que alguien editó `GTG_METADATA` — por ejemplo, para hacer pasar un
archivo viejo por reciente cambiando el `source_hash`. Sin firma, esos valores
se mostrarían como ciertos.

### Qué NO protege

**No autoriza nada.** La autorización sigue siendo la cookie de sesión y
`require_admin`. La firma solo decide si el manifiesto se muestra como
*verificado* o como *no verificado*.

### Archivo no verificado

Sin firma, con firma inválida, con versión desconocida o firmada con otro
secreto → **`NO_VERIFICADO`**. Puede seguir importándose como tabla genérica,
con más auditoría, pero no se le trata como una exportación de GTG.BIDATA ni
se confía en sus valores «originales» — esos se buscan en `exports`.

### Por qué un secreto propio y no `SESSION_SECRET`

Ciclos de vida distintos. Rotar el de sesión **cierra sesiones**; rotar este
solo hace que los archivos anteriores pasen a `NO_VERIFICADO`, que es un
estado previsto. Mezclarlos ataría dos decisiones que no tienen nada que ver.

### Rotación

Cambiar `EXPORT_SIGNING_SECRET` es seguro en cualquier momento. Consecuencia,
prevista y **no una avería**: los archivos emitidos antes pasan a
`NO_VERIFICADO`. Su rastro en `exports` sigue intacto, así que la comparación
de tres vías funciona igual.

En `development`/`test` el secreto es **efímero por proceso** (mismo patrón que
`SESSION_SECRET`): tras reiniciar el backend, un archivo exportado antes ya no
verifica. Es a propósito, y no se oculta. Fuera de esos entornos el arranque
**falla** si no está configurado.

---

## 3. Inyección de fórmulas — el riesgo no obvio

`openpyxl` convierte en fórmula cualquier cadena que empiece por `=`. Medido:

| Valor | Sin forzar | Con `data_type="s"` |
|---|---|---|
| `=1+1` | **`<f>1+1</f>`** | `<is><t>=1+1</t></is>` |
| `=cmd\|calc` | **`<f>cmd\|calc</f>`** | texto |
| `+A1`, `-2`, `@SUM(A1)` | texto | texto |

Un Modelo o una descripción que empiece por `=` produciría un archivo con
fórmulas — prohibido en este proyecto — y, en el caso de `=cmd|…`, el vector
clásico de ejecución al abrirlo.

**Mitigación:** todas las celdas pasan por `_texto()`, que fuerza
`data_type = "s"`. Y no se confía en que el código lo haga bien:
`_verificar_paquete()` inspecciona los **bytes** del archivo generado y exige
cero `<f>` en cualquier hoja. Si aparece una, el archivo no se entrega.

Nota: no se antepone `'` ni se modifica el valor. El dato del usuario se
conserva exacto; lo que cambia es cómo se **almacena** (texto, no fórmula).

---

## 4. Inyección en cabeceras

`Content-Disposition` se construye con un nombre saneado
(`[^A-Za-z0-9._-] → _`, máximo 120 caracteres). Hoy el nombre lo genera el
servidor y siempre pasa el filtro; el saneo está para que siga siendo cierto
si mañana alguien lo hace configurable. Un `\r` o un `\n` ahí sería inyección
de cabeceras.

El frontend tampoco confía: valida el `filename` recibido contra el mismo
patrón antes de escribir en disco, y si no encaja usa un nombre por defecto.

---

## 5. IDOR y alcance

- El conjunto se reconstruye **en el servidor**. El cliente manda Modelos o
  filtros, nunca filas.
- Un identificador inexistente es **404 con la lista**, no una exportación
  parcial.
- `GET /api/exports` devuelve por defecto **solo las del usuario autenticado**.
- El `export_id` viaja en cabecera (`X-GTG-Export-Id`) porque el cuerpo es el
  archivo. Es un identificador, no un secreto: sin sesión válida no sirve.

---

## 6. Fuga de información

| Riesgo | Cómo se evita |
|---|---|
| Rutas del servidor en el archivo | `filters_summary` es texto corto y controlado; INSTRUCCIONES no lleva rutas; probado |
| SHA-256 completo en la interfaz | `GET /api/exports` devuelve `source_fingerprint` de 12 caracteres, nunca `source_hash` |
| El secreto en el archivo | probado: no aparece en el manifiesto |
| Datos comerciales en caché | `Cache-Control: no-store, no-cache, must-revalidate` |
| El archivo en el repositorio | `.gitignore` ya excluye `*.xlsx`; además el archivo no se guarda en disco |

La metadata sí lleva el `source_hash` completo **dentro del archivo**: es lo
que permite detectar una fuente obsoleta al reimportar, y quien tiene el
archivo ya tiene los datos.

---

## 7. Denegación de servicio

- Límite de tasa: 10 exportaciones cada 5 minutos por identidad.
- Máximo 500 productos por archivo; más es rechazo, no recorte.
- `identificadores` acotado a 5.000 elementos por esquema (Pydantic), así que
  una lista gigante se rechaza **antes** de tocar el Excel.
- La generación es síncrona y en memoria: no deja temporales que limpiar.

---

## 8. Lo que sigue sin existir

- **Cifrado del archivo.** No se pidió, y una contraseña de Excel no es
  cifrado serio.
- **Descarga reanudable / segundo plano.** Con 500 filas no hace falta.
- **Revocación remota de un archivo ya descargado.** Es imposible: está en el
  disco del usuario. Lo que sí se puede es marcar la exportación `INVALIDATED`
  para que su reimportación se rechace.

---

## 9. Pruebas de seguridad

En `test_export_xlsx.py`: firma válida · manipulación de cuatro campos
distintos · otro secreto · seis formas de firma mal formada · el viaje de ida
y vuelta del manifiesto · cero fórmulas en el paquete · el valor que empieza
por `=` · ausencia de rutas y del secreto en la metadata · `Content-Disposition`
sin CRLF · `no-store` · el hash completo fuera del listado · 501 productos ·
Modelo inexistente · modo de selección desconocido · y que el archivo no se
guarde en SQLite.

Las pruebas de la **reimportación** (ZIP bomb, path traversal, archivo
renombrado, macros, cifrado, XXE, fórmulas reales, `export_id` de otro usuario,
metadata manipulada, 501 productos) están en `test_import_xlsx.py` desde la
fase 2026-08-26 — ahí es donde el archivo entra al sistema. Ver
[PRODUCT_XLSX_IMPORT.md](PRODUCT_XLSX_IMPORT.md) sección 3.
