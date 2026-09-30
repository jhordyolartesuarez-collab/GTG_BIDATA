# Recolector repuestos TOTAL (extensión de Chrome)

Junta, con **tu sesión ya iniciada**, los datos de cada repuesto TOTAL desde AMS y togroup y arma las filas que se
pegan en **GTG.BIDATA → FICHAS TOGROUP → Repuestos TOTAL**. Solo lee: escribe el modelo en los buscadores de
AMS/togroup y pulsa Search/Buscar/Compatible, nada más. No guarda ni envía nada en esas páginas, no toca tokens ni
cookies, no habla con GTG.BIDATA (se pega a mano) y no toca el XLSM, ZK ni la base auxiliar.

## Instalar (una vez)
1. Chrome → `chrome://extensions` → activar **Modo de desarrollador**.
2. **Cargar descomprimida** → elegir esta carpeta (`extensions/recolector-repuestos-total`).

## Usar
1. Abre **una** pestaña de AMS (`ams-de.totalbusiness.com`) y **una** de togroup (`web.togroup.com`), con sesión iniciada.
2. Clic en el ícono de la extensión → pega los modelos (uno por línea, p. ej. `TWLC1256-SP-55`) → **Recolectar**.
3. Al terminar → **Copiar filas** → en GTG.BIDATA, tarjeta *Repuestos TOTAL*, pegar y **Generar fichas**.
   La Descripción va vacía a propósito: GTG.BIDATA la toma de TOTAL_ZK.

Por modelo: AMS da N.º de parte, unidad, peso (kg), fácil de dañar y equipo; togroup da el modal «Compatible». Un
repuesto que no está en togroup no es error **solo si hay evidencia** (aviso de «sin resultados», o la lista
cargó y no trae el modelo): queda con compatibles vacíos y un aviso. Ante cualquier duda (sesión vencida, página que
no cargó, dos resultados que coinciden, peso con otra unidad, modal de otro repuesto) el modelo va a **No
recolectados** con su motivo y **no** genera fila; nunca se inventa ni se elige entre duplicados.

## Primera prueba (obligatoria: los selectores no se pudieron probar en vivo al escribirla)
Con **un solo modelo** conocido (p. ej. `TWLC1256-SP-55`, que ya tiene ficha en el Excel): comparar la fila con los
datos de la hoja PACKING 86 TOTAL. Si falla o sale distinta:
1. Pulsar **Diagnóstico de páginas** (resumen de inputs/botones/tablas de las pestañas abiertas; sin valores
   editables, contraseñas, cookies ni parámetros de la URL) y pasárselo a Claude para ajustar los selectores de `lib/dom.js`.
2. El motivo del fallo dice en qué paso se cortó (AMS: pestaña/campo/botón/datos; togroup: resultado/producto/lista/modal).

## Supuestos a confirmar en esa prueba
- En AMS los campos de solo lectura salen en este orden: N.º de parte, Nombre, Unidad, Peso neto, Fácil de dañar, y
  la primera celda útil de la tabla de productos aplicables es el código del equipo.
- El peso de AMS está en **kg** (igual que en el Excel ya revisado).
- En togroup el resultado de la lista abre el producto con `window.open`; la extensión captura esa URL.

## Pruebas (sin navegador)
`npm install && npm test` — lógica pura, funciones inyectadas sobre un DOM sintético y la orquestación con `chrome.*`
simulado. Validan el código y el formato de salida, **no** los selectores reales.
