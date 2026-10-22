# Almacén de repuestos (2026-10-22)

Reemplaza los Excel `2026_INVENTARIO_ALMACEN_DE_REPUESTOS.xlsm` e `I_O_ALDIA.xlsm`. Plan de flujo
aprobado: doc "Plan de flujo — Almacén de Repuestos en GTG.BIDATA" (Claude Docs). Todo vive en la base
auxiliar; nunca toca el XLSM ni el ZK (el ZK solo se lee para mostrar modelo y estado por SKU).

## Reglas (las garantiza la base o el servicio, no la interfaz)

| Regla | Dónde |
|---|---|
| Stock = suma del kardex, nunca un número guardado | `almacen_repuestos_service._SALDOS` |
| Kardex y chat inmutables; error = ANULACION o AJUSTE | triggers `repuesto_movimientos_sin_*`, `repuesto_mensajes_sin_*` |
| Código congelado, repuesto nunca se borra (se da de baja) | triggers `repuestos_codigo_congelado`, `repuestos_sin_borrar` |
| Nunca negativo ni por encima de lo reservado | `_verificar_stock`, DESPUÉS de escribir en la misma transacción |
| Salida con referencia TK/OT/PR o nota, motivo de lista cerrada | `referencia()`, `MOTIVOS_SALIDA` |
| Registrar y atender = permiso `ALMACEN_REPUESTOS` | `_exigir_almacen` en cada acción |

## Quién

- Rol nuevo `SOLICITANTE` (técnicos y otras áreas): solo `/almacen*`, su campana y su cuenta. Se crea con
  `crear_usuario.py NOMBRE --rol SOLICITANTE --temporal`.
- `CONTROL_CALIDAD` y `ADMINISTRADOR`: consultan y piden igual que todos.
- `ALMACEN_REPUESTOS` (JSERNA, `OTORGAR_PERMISO_ALMACEN.cmd`): ingresos, salidas, ajustes, anulaciones,
  altas, edición de ficha y atención de solicitudes. Un respaldo se otorga con `permisos_usuario.py`.

## Vistas

- `/almacen` Consulta: buscador (código, SKU, modelo ZK, descripción), disponible, «+ Pedir».
- `/almacen/solicitudes[/nueva|/:id]`: pedido con área, motivo y referencia; chat por solicitud (sondeo 5 s)
  con los cambios de estado escritos como EVENTO; bandeja del encargado.
- `/almacen/io`: formularios del encargado + kardex general con filtros y anulación.
- `/almacen/kardex/:codigo`: kardex de un repuesto con saldo después de cada movimiento.

Estados: ENVIADA → APROBADA (reserva) | RECHAZADA | CANCELADA; APROBADA → ENTREGADA (genera las SALIDAS) |
RECHAZADA | CANCELADA; ENTREGADA admite DEVOLUCION (ingreso ligado a la solicitud). Avisos: in-app + push a
la otra parte (`notificar_usuario` + `push_a_usuario` tras confirmar la transacción).

## Decisiones por defecto (sección 9 del plan; se cambian en una constante)

1. Stock base = físico del archivo 2026 a la fecha de corte (`--fecha-corte`, por defecto 2026-01-01);
   movimientos de I_O_ALDIA. Las 2 salidas que solo están en el archivo 2026 no se cargan.
2. Personal fuera del área: rol `SOLICITANTE`.
3. PR (proforma) es referencia válida (`REF_TIPOS`; por área en `REFERENCIAS_POR_AREA`).
4. Motivos: `MOTIVOS_SALIDA` (incluye CONSUMO TALLER y VENTA). El historial con motivo libre queda como
   "SIN MOTIVO" y el texto original en la nota.
5. Reserva al aprobar (disponible = saldo − aprobado sin entregar).
6. Hoja2 (FALTA/AUMENTA) no se carga; si hace falta, AJUSTE desde I/O.
7. Ubicaciones "V"/"OT" se guardan tal cual (texto).
8. Sin SKU con SKU en ZK: no se convierten solos (el código congelado no cambia).
9. Respaldo de JSERNA: a quien se le otorgue `ALMACEN_REPUESTOS`.
10. Ventas: mismo flujo, motivo VENTA / VENTA NACIONAL / PROFORMA.

## Carga inicial

`CARGAR_ALMACEN_REPUESTOS.cmd` (lee `REPUESTOS_MIGRACION\`): ensayo sobre una copia de la base, informe de
omitidos y bloqueantes, contraste con `STOCK_CALCULADO` del Excel de errores; carga real solo sin
bloqueantes, una sola vez y con la palabra CONFIRMAR. Lógica en `almacen_repuestos_migracion.py`. Los IDs
sin SKU de I_O_ALDIA se traducen con `MAPEO_ID_SIN_SKU` (CONFIRMA = SI, o confianza ALTA sin un NO).

Ensayo del 2026-10-22 con los Excel sin decisiones: 1.913 repuestos, 1.898 inventarios iniciales, 162
salidas y 12 ingresos; 22 bloqueantes (13 movimientos sin destino seguro, 5 filas sin SKU con stock y sin
descripción, 2 SKU duplicados, el SKU "SSS", el saldo negativo de 23134). Todos están en
`ERRORES_MIGRACION_REPUESTOS.xlsx`.

## Pendiente (fase 4 del plan)

Exportar el kardex a Excel por TK/OT/periodo y alertas de stock mínimo.
