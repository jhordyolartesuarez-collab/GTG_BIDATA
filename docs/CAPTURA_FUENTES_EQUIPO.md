# Captura de fuentes por el equipo (MAN / ESPEC / ALLI)

Especificacion acordada con el usuario el 2026-09-22. Extiende la base ya
commiteada en `2c0a0ef` (`/fotos-fuentes`, `foto_fuentes_service.py`), no la
reemplaza desde cero. Relacionado: [[INDEX]].

## Decisiones del usuario

- **Identificacion**: modelo o SKU escrito a mano, o elegido de una lista.
  Siempre hay SKU. Un modelo no se repite entre marcas. Foto de caja con
  deteccion automatica: DESCARTADO (no hay OCR, ver abajo).
- **Dos modos de captura**:
  - *Por packing*: lista de modelos NEW del packing (reusar
    `togroup_pipeline_service.resolver_modelos_packing`, fuente
    `DESCARGA CONTENEDORES.xlsx`). Se usa cuando llega un contenedor.
    Varios dispositivos pueden trabajar a la vez sobre el mismo modelo.
  - *Independiente*: productos sueltos. Al elegir un modelo se **bloquea**
    la subida de fuentes desde otros dispositivos.
- **Cada packing es una fuente nueva**: el mismo modelo en P2026-1 y luego
  en P2026-4 son dos capturas distintas, cada una en su carpeta. **A
  Copilot se envia siempre la ultima captura.**
- **Flujo**: identificar -> fotos -> revisar -> subir. Estilo WhatsApp:
  se toman/eligen varias fotos, quedan en una bandeja, y se asignan por
  grupo (Manual, Especificaciones, Producto) antes de subir. Tambien se
  pueden adjuntar PDF e imagenes existentes. **Revisado en Fase 3**: "Subir"
  no cierra la pantalla (sube, limpia la bandeja, se sigue viendo/agregando
  a la misma captura); en modo independiente, "Terminar" es el boton
  explicito que ademas libera el candado y cierra.
- **Manual (MAN)**: opcional, todas las paginas, una foto por pagina.
  Salida: un PDF. Se conservan las fotos originales. Opcion de **importar
  un PDF** conseguido por otro lado. Correccion de perspectiva, rotacion,
  brillo y bordes **en vivo con la camara abierta, como un escaner**.
- **Especificaciones (ESPEC)**: cualquier fuente tecnica visible (placa,
  sticker, etiqueta de caja, tabla impresa, grabado, accesorios,
  advertencias). Con clasificacion. Hay productos sin nada de eso (ej. un
  trapo): ahi la ficha sale de lo visual y de medidas.
- **Producto (ALLI)**: solo para que Copilot identifique el producto, no
  son imagenes comerciales. Sin quitar fondo, sin deteccion de borrosas.
  **La primera foto es la del producto completo.**
- **Sin OCR local**: el equipo no da. Copilot razona sobre las 3 fuentes.
- **Todo envio a Copilot de varias imagenes va en PDF.**
- **Almacenamiento**: `C:\Users\Intel\Documents\BD_MEJORADA\BIGDATA`.

## Defaults que tomo el orquestador (el usuario no los contesto)

Cambiar solo si el usuario lo pide.

1. Dispositivos: todos (la app ya es web/PWA responsive).
2. Si el modelo ya existe en la BD productiva: se permite capturar igual,
   con aviso "ya existe en BD" (capturar fuentes no escribe el XLSM).
3. Datos contradictorios entre fotos: se reusa la auditoria existente de
   TOGroup (`togroup_item_audits`) -- no se inventa otro mecanismo.
4. ALLI: sin fotos minimas obligatorias; solo la regla "la primera es el
   producto completo".
5. Sin deteccion de pagina borrosa: el escaner en vivo cubre el caso.
6. ESPEC sin fuente fisica: una casilla "Sin placa/etiqueta" + fotos con
   cinta metrica (clasificacion MEDIDAS) + nota de texto libre corta. Esa
   nota va al prompt de Copilot.
7. "Ultima captura" = la creada mas recientemente, sea de packing o
   independiente.
8. Candado de modo independiente: por modelo, dueño = dispositivo. Se
   libera al Terminar o desde el mismo dispositivo; un admin puede
   liberarlo. Sin TTL. Es un cuarto candado, distinto de los tres de
   CLAUDE.md sec. 1. **Revisado en Fase 3** (prueba real, 2026-09-22): tomar
   el candado sin uno activo continua por defecto la ULTIMA captura
   independiente del modelo si ya existe una -- crear una carpeta nueva
   exige el boton explicito "Empezar captura nueva". Antes (Fase 1) cada
   toma sin candado activo generaba carpeta nueva siempre; eso hacia
   parecer que "se perdia todo" al retomar un modelo ya empezado.

## Estructura en disco

```
BIGDATA/
  PACKING/P2026-1/<MODELO>/{MAN,ESPEC,ALLI}/...
  PACKING/P2026-4/<MODELO>/{MAN,ESPEC,ALLI}/...
  INDEPENDIENTE/<MODELO>/<AAAAMMDD-HHMMSS>/{MAN,ESPEC,ALLI}/...
```

Cada grupo: `originales/` (fotos crudas) + el PDF unido
(`<MODELO>_MAN.pdf`, `<MODELO>_ESPEC.pdf`, `<MODELO>_ALLI.pdf`). ESPEC guarda
la clasificacion de cada foto en un `.json` pequeño junto a las fotos.

## Fases

- **Fase 1** (sin dependencias nuevas): estructura BIGDATA, dos modos
  (lista de packing + independiente), candado independiente, bandeja
  estilo WhatsApp con asignacion por grupo, importar PDF de manual,
  clasificacion ESPEC + "sin placa" + nota, ALLI como PDF, y que
  `construir_fuentes`/el bridge tomen la ultima captura de BIGDATA.
- **Fase 2**: escaner en vivo en el navegador (bordes, perspectiva,
  brillo) para MAN y ESPEC. Unica fase que justifica una dependencia nueva.

## Pendiente de verificar

Nada de esto se probo todavia contra Copilot real con 3 PDF adjuntos.
