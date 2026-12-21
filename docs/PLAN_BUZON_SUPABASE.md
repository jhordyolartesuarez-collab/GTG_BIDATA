# Plan: Supabase como buzon entre internet y la PC (sin Funnel)

Estado (2026-12-21): en uso la etapa 1 (consultar productos sin PC) y la 4 (Operaciones sin PC); la 2 y la 3 (Calidad)
se retiraron. La entrada ya no es Netlify ni el Funnel sino [[ENTRADA_CLOUDFLARE]]: donde abajo dice Netlify, leer
Cloudflare. Aprobado el 2026-10-15. Plan Supabase: GRATUITO (solo intermediario). Reemplaza la fase 6 de
[[MIGRACION_SUPABASE_PLAN]] (backend en la nube): el backend sigue en la PC, pero ya no se expone a internet.

## Por que
2026-10-15: tras apagar la PC la noche anterior, el nombre publico del Funnel dio NXDOMAIN en 8.8.8.8, 1.1.1.1 y
9.9.9.9 durante ~10 min despues de encender; el backend respondia 200 por IP pero ningun celular llegaba
(evidencia: log de uvicorn sin peticiones externas hasta 08:36, cuando el celular paso de wifi a datos). La PC de
la empresa se apaga todas las noches, asi que el problema se repite cada manana. Con el buzon, la PC solo hace
conexiones de SALIDA: sin Funnel, sin DNS publico propio, sin exponer la PC.

## Arquitectura
```
Celular/PC -> Netlify (frontend estatico) -> Supabase (espejo de lectura + buzon de cambios + fotos en transito)
                                                ^
                         PC (backend actual) ---+ consulta hacia afuera, aplica al Excel/carpeta, vacia el buzon
```
- **Espejo de lectura** (ya existe: fases 1, 3 y 4 de [[MIGRACION_SUPABASE_PLAN]]): productos y ZK. NO se vacia;
  es lo que se consulta con la PC apagada. Chico (estimado: decenas de MB, sin medir).
- **Buzon de cambios** (nuevo): una fila por solicitud (`id`, `usuario`, `tipo`, `payload`, `version_base`,
  `estado` PENDIENTE/APLICADO/RECHAZADO, `motivo`, fechas). La PC la toma, la aplica por el pipeline de siempre
  (mismas validaciones, `write_plan`, `avance_service`/`vigente_service`/`ft_web_service`) y escribe el resultado.
  Se borra solo despues de APLICADO/RECHAZADO y visto por el usuario (o a los N dias).
- **Fotos en transito** (Supabase Storage): el celular sube, la PC descarga, verifica hash contra lo subido y
  RECIEN ENTONCES borra del Storage. Nunca borrar antes de verificar la copia local.
- **Lo que sigue solo en la PC**: Copilot, recolector de repuestos, Selenium, informes pesados. Llegan igual por
  el buzon como solicitudes.

## Reglas que no cambian
- Excel/XLSM sigue siendo la fuente de verdad (seccion 1 de CLAUDE.md y regla 15) hasta el corte de
  [[MIGRACION_SUPABASE_PLAN]] fase 5, que es una decision aparte.
- Ningun guardado depende de que Supabase este disponible para la PC local.
- `service_role` solo en el `.env` de la PC. El frontend usa la clave publica + RLS en TODAS las tablas.
- La PC nunca aplica un cambio en estado incierto ni reintenta en bucle (mismas reglas que Copilot/TG10911576).

## Lo dificil (decidir antes de la etapa 2)
1. **Conflictos.** Un cambio hecho sobre datos viejos puede chocar con uno nuevo. Cada solicitud lleva
   `version_base` por producto; si el producto cambio desde entonces, RECHAZADO con motivo, nunca se pisa.
2. **Experiencia asincronica.** Hoy se guarda y se ve el resultado. Con buzon: "pendiente" -> "aplicado" o
   "rechazado". Lo que necesita calculo de la PC (vista previa de alta, ACTUALIZAR DATA) solo funciona con la PC
   encendida; con la PC apagada se muestra "solo lectura, la PC esta apagada".
3. **Login y permisos.** Hoy: cookies + aprobacion de dispositivos (JOLARTE) + roles + permisos funcionales.
   Hay que llevarlo a Supabase Auth + RLS sin perder la aprobacion de dispositivos ni `debe_cambiar_password`.
   Es la parte mas delicada; se hace y se audita aparte.
4. **Fotos y tamano.** ~100 MB por packing. Tope de Storage con aviso; si la PC no recoge en X horas, avisar.
5. **Plan de Supabase.** El gratuito pausa proyectos inactivos y tiene limites de Storage; confirmar plan.

## Etapas (cada una reversible; el Funnel se apaga recien al final)
1. **Netlify + espejo de lectura.** Frontend en Netlify; con la PC apagada lee de Supabase en solo lectura.
   Con la PC encendida, sigue entrando por el Funnel como hoy. Salida: la app abre siempre, nunca la pantalla
   "servidor no disponible".
2. **Buzon con un caso de bajo riesgo.** Solo observaciones de Fotos de fuentes. Prueba sincronizacion,
   conflictos, vaciado y avisos. Salida: N dias sin perdidas ni duplicados, comparando con el log de la PC.
3. **Fotos por Storage.** Subida al Storage + recogida verificada por hash + vaciado. Salida: 0 fotos perdidas.
4. **Resto de escrituras** (edicion, alta, casos, TOGroup), una por una, con su prueba de conflicto.
5. **Login en Supabase Auth.** Con auditoria de seguridad propia.
6. **Corte del Funnel.** `tailscale funnel --https=443 off` (nunca `reset`) solo cuando 1-5 esten en verde y
   con autorizacion explicita. Reversible encendiendolo de nuevo.

## Mientras tanto
- Tarea programada de Windows que corre `INICIAR_GTG_BIDATA_REMOTO.cmd` al iniciar sesion (pendiente de
  autorizacion y de confirmar el usuario de Windows: `CALIDAD` o `Intel`). Adelanta la espera de DNS, no la quita.
- Si el wifi no entra por la manana: datos moviles o DNS privado `dns.google` en el celular.

## Etapa 1: como quedo (2026-10-16)
- `netlify.toml`: build de `frontend/`, `/api/*` reenviado a la PC por el Funnel (mismo origen, la cookie sirve).
  Si la PC no responde (fetch falla o el proxy da 502/503/504), `AuthContext` muestra `ModoLectura`: entrar,
  buscar por modelo/SKU/descripcion y ver la ficha (campos + pares Campo/Valor), nada mas. Solo aparece si el
  build tiene `VITE_SUPABASE_URL` + `VITE_SUPABASE_ANON_KEY` (variables del sitio en Netlify); el build de la PC
  no las tiene y sigue mostrando "servidor no disponible".
- Login de solo lectura (parte minima de la etapa 5, adelantada): al iniciar sesion en la PC con dispositivo
  aprobado y sin contrasena temporal, `supabase_lectura.conceder` crea/actualiza `<usuario>@gtg-bidata.invalid`
  en Supabase Auth con la MISMA contrasena y `app_metadata.gtg_lector=true` (solo service_role lo escribe).
  `create_admin.py` desactivar/reset borra la cuenta espejo. Bandera `SUPABASE_LECTURA_WEB` (apagada).
- `supabase/migrations/0003_lectura_web.sql`: RLS de SELECT en `productos` solo con esa marca; anon/authenticated
  sin escritura en ninguna tabla.
- Limites conocidos: en modo lectura no hay aprobacion de dispositivo (usuario+contrasena bastan); un usuario
  revocado conserva hasta 1 h su token ya emitido; solo productos (ZK vacio en Supabase). Por Netlify los
  dispositivos se aprueban de nuevo (la cookie de dispositivo es por dominio).
- 2026-10-16: migracion 0003 APLICADA en gtg-bidata y probada en real con 2 cuentas temporales (borradas): anonimo
  401, lector lee y busca, lector no escribe (403) ni lee operaciones/historial/zk (403), cuenta sin marca lee 0
  filas, revocado no entra.
- Activar (en orden): `SUPABASE_LECTURA_WEB=true` + reinicio del backend -> cada
  usuario entra una vez con la PC encendida -> sitio Netlify con las 2 variables -> probar con la PC apagada.

## Etapa 2: como quedo (2026-10-16)
**RETIRADA el 2026-12-21 (Jhordy: no se iba a usar), igual que la etapa 3.** Lo que sigue es historia. La tabla
`packing_modelos` y el bucket `fotos-transito` quedan en Supabase sin uso y cerrados (migracion 0007); se pueden borrar.
- `supabase/migrations/0004_buzon.sql` (APLICADA en gtg-bidata): tabla `buzon` (id, usuario, tipo, payload, estado
  PENDIENTE/APLICADO/RECHAZADO, motivo, creado_at, procesado_at, cliente_id unico). El navegador solo inserta
  `tipo`, `payload` y `cliente_id` (privilegio por columna): `usuario` sale del token y no puede fijar estado ni
  fechas; ve solo lo suyo; no edita ni borra. Solo tipo `VEREDICTO`.
- Modo solo lectura, pestana "Revision de calidad": packing + modelo + Conforme/Observacion (mismos chips) + nota.
  Borrador en el navegador; reintentar usa el mismo `cliente_id` (409 = ya habia llegado, no duplica). "Mis envios"
  muestra Pendiente / Aplicado / Rechazado con el motivo.
- PC: `app/services/supabase_buzon.py`, hilo cada 20 s con `SUPABASE_BUZON=true` (apagada por defecto). Revalida el
  usuario (activo, sin contrasena temporal, calidad o administrador), aplica por `guardar_veredicto` de siempre con
  `revisado_at` = hora del envio, y RECHAZA si el modelo se reviso en la PC despues del envio (nunca pisa). Error
  inesperado = RECHAZADO ("vuelve a enviarlo"), nunca reintento en bucle. Purga resueltas a los 30 dias. Cada
  solicitud queda en `logs/backend.log` ("Buzon: solicitud N de X -> ESTADO") para comparar contra Supabase.
- Prueba real (cuentas y BIGDATA temporales, todo borrado): 17/17 (anonimo 401, duplicado 409, no fija usuario/
  estado/fecha 403, tipo fuera de catalogo 400, solo ve lo suyo, no edita ni borra, la PC aplica el valido y rechaza
  al usuario sin permiso, segunda vuelta no hace nada).
- Activar: merge + ACTUALIZAR + `SUPABASE_BUZON=true` en `.env` + reinicio. Salida de la etapa: N dias sin perdidas
  ni duplicados comparando el log con la tabla.

## Etapa 3: como quedo (2026-10-16) -- RETIRADA el 2026-12-21
- `supabase/migrations/0005_fotos_transito.sql` (APLICADA): tabla `packing_modelos` (copia de solo lectura de los
  ultimos 10 packings, por ano y numero), bucket privado `fotos-transito` (15 MB, solo imagenes declaradas) donde
  cada usuario sube SOLO a `<usuario>/...` sin poder leer, pisar ni borrar lo ajeno, y buzon con tipo `FOTO`.
- Modo solo lectura, pestana "Fotos de packing": elegir packing y modelo de la copia, la MISMA camara de la app
  (Producto, Manual con escaner, Especificaciones; sin video ni Evidencia) y la MISMA cola (`useSubidaEvidencia`
  con `subir` propio): copia en el celular (IndexedDB), reintentos, `foto_id` = id de la toma, cliente_id derivado
  de ese id -> reintentar no duplica ni el archivo ni la fila. Lo que no alcanzo a subir lo retoma tambien la app
  normal al volver la PC (mismo `foto_id`, la PC no duplica).
- PC (`supabase_buzon.py`, misma bandera `SUPABASE_BUZON`): descarga, verifica sha256, `agregar` con `foto_id`
  (+ `guardar_corregida` si vino la version del escaner), marca APLICADO y recien entonces borra del bucket. Lo que
  no es imagen o llego danado queda RECHAZADO con motivo. Cada vuelta tambien rehace `packing_modelos` si cambio el
  Excel de contenedores. Purga a 30 dias borra filas y archivos.
- Ojo al verificar a mano: tras descargar un archivo, el CDN de Supabase puede seguir respondiendo 200 aunque ya se
  haya borrado; mirar el listado del bucket, no un GET.
- Prueba real (cuentas y BIGDATA temporales, todo borrado): 18/18.
- Limite: plan gratuito, 1 GB de Storage. La PC vacia el bucket en cada vuelta al estar encendida.

## Etapa 4: Operaciones sin PC (2026-12-21)
Copia de sus pantallas (`operaciones_copia`, `lectores_operaciones`) y buzon tipo `DESCARGA`, migracion 0007 (APLICADA el
2026-12-21), bandera `SUPABASE_OPERACIONES`, que reemplaza a `SUPABASE_BUZON`. A diferencia de las otras, una DESCARGA
aplicada se borra al instante, no a los 30 dias. El detalle esta en «Sin PC» de [[OPERACIONES]].
