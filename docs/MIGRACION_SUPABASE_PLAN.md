# Plan: BD_PRODUCTOS y ZK a Supabase (dejar de usar Excel)

Estado: PROPUESTA para revisar, sin codigo. Decision del usuario (2026-10-09): Supabase pasa a ser la
fuente de verdad y el XLSM deja de usarse; esto reemplaza la regla "conservar intacto el XLSM/VBA" de
CLAUDE.md seccion 1 (hay que actualizarla al aprobar). Las demas reglas (CI no se toca, CJ/CK/CL solo desde
`avance_service`/`vigente_service`/`ft_web_service`, nunca inventar valores, nada productivo sin paso explicito)
se mantienen tal cual.

## Que cambia (medido en el codigo)
- 47 archivos tocan Excel (`get_bd_productos_cache`, `xlsm_xml_writer`, `openpyxl`, `EXCEL_PATH`/`ZK_PATH`).
- Se JUBILAN al final: `xlsm_xml_writer`, `safe_save`/`replace`/`temp_*`, `calc_chain`, conciliacion de Excel,
  `file_availability`, vinculos externos, hash del XLSM (el guardado pasa a ser una transaccion Postgres).
- Se CONSERVAN: reglas de negocio, `pending_flags`, audit/validation, historial de operaciones, interfaz.
- La base auxiliar SQLite (~35 tablas: usuarios, sesiones, borradores, casos, TOGroup, notificaciones) puede seguir
  en SQLite al principio; migrarla es una fase aparte (fase 6), no bloquea.

## Fases (cada una con criterio de salida; nada se apaga hasta pasar la siguiente)
1. **Modelo.** Tablas `productos` (una fila por modelo, las 90 columnas con tipos), `zk`, `operaciones` e
   `historial_cambios` (quien/cuando/antes/despues, reemplaza `operations`/`product_changes`). Clave: Modelo
   normalizado unico + SKU. Respaldo diario (PITR de Supabase Pro). Salida: esquema revisado por ti.
2. **Carga y comparacion.** Script de carga desde el XLSM/ZK reales (solo lectura) y reporte de diferencias
   fila a fila, columna a columna. Salida: 0 diferencias (7.940 productos, 18.459 filas ZK).
3. **Lectura desde Supabase.** `excel_reader`/`zk_consulta` leen de Postgres detras de la misma interfaz
   (bandera `DATA_SOURCE=excel|supabase`). Dashboard, listados, busqueda y la API de diseno
   (`docs/LECTURA_DISENO.md`, ya hecha) dan lo mismo en ambos modos. Salida: pruebas de equivalencia en verde.
4. **Escritura en Supabase.** Alta/edicion/ACTUALIZAR DATA/import como transacciones con control de version por
   fila (no se pierde un cambio concurrente); CJ/CK/CL recalculadas por los servicios de siempre. Se ejecuta
   en paralelo con Excel (doble escritura) un periodo corto, con comparacion diaria.
5. **Corte.** `DATA_SOURCE=supabase`, XLSM/ZK pasan a respaldo de solo lectura, se retira el codigo de la lista
   de arriba. Reversible hasta este punto cambiando la bandera.
6. **Nube del backend.** Hosting del backend FastAPI (Fly/Render/VPS: necesita Chrome para Selenium de
   Copilot y disco para fotos hasta pasarlas a Supabase Storage) y frontend en Netlify. Hasta entonces el
   backend sigue en tu PC apuntando a Supabase; eso ya elimina la dependencia de la carpeta compartida.

## Decisiones tuyas antes de la fase 1
- Plan Supabase: Pro (~25 USD/mes) por respaldos y sin pausa; region cercana (Sao Paulo o US East).
- ZK: hoy es un Excel exportado del sistema. En Supabase seria una tabla que se recarga subiendo ese export
  (pantalla de carga con validacion). Confirmar que no hay otra forma de obtenerlo (API del sistema).
- Quien mas escribe hoy en el Excel fuera de la app (macros VBA, otras personas): hay que inventariarlo o
  su trabajo se perderia al cortar.
- Fotos: seguir en disco local hasta la fase 6, luego Supabase Storage.

## Riesgos
- Equivalencia de reglas (vigente/avance/FT.WEB): se cubre con la comparacion de las fases 2-4, no con confianza.
- Doble escritura: fuente de verdad unica por fase (fase 4 escribe en ambos, lee de Excel hasta pasar la comparacion).
- Secretos: la clave service-role vive solo en el backend; RLS activado en todas las tablas; nunca en el frontend.
