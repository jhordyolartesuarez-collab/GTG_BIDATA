# Seguridad de ACTUALIZAR DATA

> **Nota de origen.** Creado el 2026-08-27. El encargo de esta fase lo daba por
> existente; nunca se había escrito. Sólo recoge barreras verificadas en el
> código, no intenciones.

## 1. La barrera principal: no hay vía de escritura

ACTUALIZAR DATA **no puede reemplazar producción**. No existe endpoint, botón
ni parámetro que lo haga. Lo máximo que ofrece es un ensayo sobre una copia
descartable.

La prueba que enumera el esquema OpenAPI sigue siendo la guardia de esto: si
alguien añadiera un `POST` capaz de escribir en producción, esa prueba lo
delata. La única ruta a producción es el script de consola
`backend/scripts/aplicar_candidata_a_produccion.py`, que exige la palabra
exacta `CONFIRMAR`, comprueba disponibilidad en tres puntos, respalda antes de
tocar nada y restaura si la verificación posterior falla.

## 2. Autorización

- `require_admin` en el backend es la barrera real. `ProtectedRoute` en el
  frontend sólo exige sesión: es comodidad de navegación, no seguridad.
- `POST /analizar` está limitado a 6 por minuto y `POST /{id}/plan` a 10 —
  el análisis recorre 7.622 productos y 18.280 filas de ZK, así que el límite
  protege el recurso compartido, no sólo el backend.

## 3. Lo que nunca sale a la interfaz

- Rutas del servidor (`\\192.168.2.30\...`, rutas locales).
- Hashes completos por defecto: se muestran los primeros 12 caracteres, con el
  valor completo en `title` para poder copiarlo a propósito.
- Tokens.
- Texto de excepciones de Python. La traducción de errores vive en
  `save_error_catalog.py`, fuente única, y no se duplica en TypeScript.

## 4. Aislamiento del ensayo

`update_data_dryrun_service.ejecutar()`:

- copia `settings.EXCEL_PATH` a un temporal propio por ejecución;
- **nunca** reutiliza una copia entre modos ni entre ejecuciones;
- no abre lock ni respaldo sobre el productivo;
- no pasa por `safe_save_service` y no llega a `os.replace()`;
- borra copia y salida en un `finally`.

`XmlWritePlan` valida por su cuenta que `output_path != source_path` y que
termine en `.xlsm`; el escritor vuelve a comprobar que la salida esté dentro de
`allowed_output_dir` y que no exista ya (nunca sobrescribe).

> Si el proceso muere a mitad (por ejemplo, matando la suite E2E), el `finally`
> no corre y quedan temporales huérfanos en `TEMP_DIR`. Son copias del libro,
> no destinos de un `rename`, así que no comprometen nada; se limpian a mano.

## 5. Control de concurrencia optimista

Tres capas independientes, todas verificadas contra el archivo real:

1. `crear_plan()` rechaza si el hash del XLSM o del ZK cambió desde el análisis.
2. `revalidar()` compara las tres vías celda a celda y marca bloqueantes.
3. `write_plan`/`write_plan_batch` rechazan si el hash del origen no coincide
   con el del plan, y **por celda** si el valor actual no coincide con
   `expected_old_value`.

La tercera es la que hace imposible escribir sobre un cambio ajeno aunque las
dos primeras se saltaran.

## 6. Integridad del paquete de salida

El escritor no reserializa XML: corta bytes y copia el resto tal cual. Después
de cada escritura se verifica (`temp_verification_service` +
`_verificar_invariantes`):

- ZIP válido, sin entradas duplicadas ni relaciones huérfanas;
- tabla `data` y su rango intactos, 90 columnas;
- Modelo, SKU, CI (Nº ORDEN) y CJ (AVANCE) idénticos en todas las filas;
- VBA íntegro (por paridad con el origen, no por presencia fija);
- cero fórmulas; sin `calcChain`, sin `externalLinks`, sin `connections`;
- ninguna diferencia fuera de las celdas del plan, salvo VIGENTE/FT. WEB en
  filas que el plan sí tocó.

Cualquier fallo ⇒ `INVARIANTE_ROTA`, y el temporal no se promueve a nada.

## 7. Entradas no confiables

`analizar()` no acepta datos del usuario: lee las dos fuentes configuradas. Los
únicos parámetros que llegan del cliente son de filtrado y selección
(`analisis_id`, `modo`, `clasificacion`, claves de producto a excluir). Un
`modo` desconocido es un error de dominio explícito, nunca un filtro ignorado
en silencio.

Las rutas de los dos Excel vienen de `config.py`/`.env` y de ningún otro sitio;
`production_path_guard` rechaza además el XLSM legacy del equipo SAFARI como
origen o destino de cualquier escritura.

## 8. Evidencia

Cada plan y cada ensayo dejan registro propio (`update_data_plans`,
`update_data_plan_cells`, `update_data_dryruns`) con hashes **de la copia**
—nunca de producción—, procedencia, contadores por naturaleza, invariantes y
resultado. La evidencia no se borra: los ensayos históricos se conservan aunque
su plan ya no se use.
