# Lectura de solo lectura para diseño (Power Query)

`POST /api/lectura/productos` entrega a diseño las filas de BD_PRODUCTOS (mismas
columnas de la hoja) sin carpeta compartida. No escribe nada.

- Activación: poner `LECTURA_DISENO_TOKEN` en `.env` y reiniciar el backend. Vacío = 404.
- Auth: `Authorization: Bearer <token>` (no usa sesión ni dispositivo). Límite 30/min.
- Cuerpo: `{"modelos": ["A1","B2"]}` -> esas filas en ese orden; `{"modelos": null}` o `{}` -> TODA la base;
  `solo_vigente: true` descarta los DESCONTINUADOS (con o sin lista). Respuesta: `{total, no_encontrados, filas:[{encabezado: valor}]}`.

Power Query (Datos > Obtener datos > Consulta en blanco > Editor avanzado), con su lista en la tabla `Modelos`:

```
let
  lista = Excel.CurrentWorkbook(){[Name="Modelos"]}[Content][MODELO],
  r = Json.Document(Web.Contents("https://<host>/api/lectura/productos", [
        Headers=[#"Authorization"="Bearer <token>", #"Content-Type"="application/json"],
        Content=Json.FromValue([modelos=lista])])),
  t = Table.FromRecords(r[filas])
in t
```

Los modelos que no existen vienen en `no_encontrados` (no se inventan filas).
