# Bandeja de las OT de Garantías (2026-11-30)

El técnico adjunta fotos y videos a su OT desde el celular. Todo queda en una **bandeja temporal por OT**:
nada se sube a Garantías y nada se borra solo (todavía).

## Flujo del técnico

1. Menú **OT: fotos y videos** (`/ot`), visible para los roles del almacén (ADMINISTRADOR, CONTROL_CALIDAD,
   SOLICITANTE, GARANTIAS).
2. Escribe el número de OT (`3107`, `OT3107` u `OT-3107`). Aparece la ficha que tiene Garantías (solo lectura,
   la misma de `ReferenciaGarantias`) y la bandeja de esa OT. La OT queda en la dirección (`/ot?ot=3107`).
3. **Adjuntar fotos y videos** abre la cámara de la app (foto y video). **Subir desde la galería** sirve para
   lo grabado con otra app o cámara.

Cada foto/video se guarda primero en el celular (IndexedDB, base `gtg-subida-ot`) y sale de ahí solo cuando el
servidor lo guardó. Un corte o un 5xx se reintentan solos (2 s, 5 s, 15 s, 30 s); lo que reintentar no arregla
queda con Reintentar / Descartar. Cada envío lleva `cliente_id=ot-<id>`: reintentar nunca duplica.

## API (`/api/ot`, cualquier usuario con almacén)

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/{ot}/adjuntos` | Lista la bandeja: `id, tipo (FOTO/VIDEO), bytes, subido_por, subido_at` |
| POST | `/{ot}/fotos?cliente_id=` | Cuerpo crudo JPEG/PNG/WebP, máx. 25 MB. Se recodifica a JPEG (lado mayor 2000 px) |
| POST | `/{ot}/videos?cliente_id=` | Cuerpo crudo, máx. 500 MB, el tipo se reconoce por los primeros bytes |
| GET | `/{ot}/adjuntos/{id}/miniatura` | Miniatura (solo fotos) |
| GET | `/{ot}/adjuntos/{id}` | El archivo original |

Límites por OT: 100 fotos y 20 videos. Los archivos viven en `BIGDATA_DIR/OT_ADJUNTOS/<ot>/` y las filas en la
tabla `ot_adjuntos` del historial.

## Pendiente (otros PR)

- Pantalla de Calidad para elegir qué fotos van al informe.
- Borrar lo no elegido 30 días después de cerrar la OT.
- Preselección y borrador del informe con IA.
- Subir lo elegido a Garantías.
- Disparador remoto (botón Bluetooth del arnés) en la cámara.
